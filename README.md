# soop

A patient simulator for testing a clinic's AI phone agent. soop places real phone calls to the
agent's test line, plays a realistic patient with a goal, and keeps a two-sided recording, a
timestamped transcript and a latency report of every call, so bugs can be found, cited by
timestamp, and fixed.

## Features

- **One command per call, one for all of them.** `uv run soop call <scenario>` starts the voice
  worker, dials, holds the conversation, hangs up and writes the call to `recordings/`.
  `uv run soop campaign` places one call per scenario, in order and one at a time, through a
  single worker, and ends with a table of every call.
- **Calls one number only.** The destination is the designated test line, +1-805-439-8008. It is
  a constant checked against a one-entry allowlist when the code loads and again when each call
  is placed; the clinic's production line is refused by name. There is no option or environment
  variable that changes it.
- **Behaves like a caller, not a script.** The bot lets the clinic agent greet first, answers in
  one or two spoken sentences, reveals details only when asked, stops talking when interrupted,
  steers toward its goal, then says goodbye and hangs up itself.
- **Handles dead air.** If the clinic agent goes quiet for 20 s, the bot asks "Hello? Are you
  still there?"; if the line stays quiet another 20 s, it says goodbye and hangs up.
- **Can interrupt, go quiet or switch language on purpose.** A scenario with `barge_in` makes
  the bot talk over the clinic agent once it has been speaking for a set time;
  `pause_before_reply_seconds` makes it go silent before two of its replies, to see whether the
  agent checks in or hangs up; `language: es` gives it a Spanish voice and has both languages
  transcribed, for a caller who asks for Spanish.
- **Scenarios are files.** Each `scenarios/NN-<id>.yaml` holds a persona (facts it reveals when
  asked, steps it works through, reactions, a hidden truth), the goal, and what a correct clinic
  agent should do. Existing-patient scenarios use the registered test identity. Sixteen cover
  the [scenario table](#scenarios) below, and `soop check` confirms every scenario's voice
  exists in the Inworld account and speaks the caller's language.
- **Evidence for every call.** `recordings/NN-<scenario>/` gets `call.ogg` (left channel = clinic
  agent, right channel = patient bot), `transcript.txt` with `[m:ss]` offsets that match the
  audio, and `report.json` (the full session report plus per-turn latency).
- **Latency you can compare.** `uv run soop latency` prints one row per call from its
  `report.json` (the bot's reply time and the stages inside it), then every turn of those calls
  pooled, so a change to the pipeline can be judged on the calls before and after it.
- **Pipeline mode.** Deepgram Flux speech-to-text, Claude Haiku 5.5, Inworld TTS-2 Flash, on
  LiveKit Agents 1.8, with `.env` switches for Claude Sonnet, AssemblyAI and Cartesia. No
  speech-to-speech models. [`golden-docs/architecture.md`](golden-docs/architecture.md) explains
  every choice and logs what each round of calls changed.
- **Bounded calls.** Ringing is capped at 30 s, each call at its scenario's `max_minutes` (never
  more than 5), and Ctrl+C hangs up before it exits.
- **Bug leads, then a curated report.** `uv run soop review --all` has Claude read every call
  against a fixed rubric and writes candidate issues, with severity, timestamp and quote, to
  each call's `findings.md`, marked unverified. It then groups them across calls into
  `recordings/findings_overall.md`: one table row per issue, most severe first, with every call
  it was seen on, so each issue is checked once. Only issues a person has heard in the
  recording go into [`reports/bugs.md`](reports/bugs.md).

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/); `ffmpeg` only for `--mp3`.
- Accounts: a [LiveKit Cloud](https://cloud.livekit.io) project (the free Build plan is enough),
  [Telnyx](https://telnyx.com) at the Paid level, and API keys for
  [Anthropic](https://console.anthropic.com), [Deepgram](https://console.deepgram.com) and
  [Inworld](https://platform.inworld.ai).

## Setup

### 1. Install

```bash
uv sync
cp .env.example .env
```

Fill in `.env`; every variable is described in [`.env.example`](.env.example). The LiveKit URL,
key and secret are under Settings → API keys in the LiveKit dashboard.

### 2. Telnyx → LiveKit outbound trunk (one time)

LiveKit's own phone numbers are inbound-only, so outbound calls go through a carrier trunk. A
Telnyx trial account can only call numbers you have verified, so the account has to be at the
Paid level. LiveKit's [Telnyx guide](https://docs.livekit.io/telephony/start/providers/telnyx/)
covers the same steps.

Menu names below are from the Telnyx portal's Voice Suite (sidebar → Voice Suite).

1. **Upgrade Telnyx to Paid**: add a card and the $10 minimum top-up.
2. **Buy a number**: Phone Numbers → Buy number, any US local number (about $1 a month). It is
   the caller ID the clinic sees.
3. **Outbound voice profile**: Outbound Voice → Outbound Voice Profiles. The account's
   *Default* profile (service plan Global) works; Create Profile makes a dedicated one (traffic
   type *Conversational*).
4. **SIP connection**: SIP Trunking → Create SIP Connection. The wizard's pages:
   - Name it (for example `soop-livekit`), pick *FQDN*, Next.
   - *+ Add FQDN*: your LiveKit project's SIP host, port 5060, DNS record type A. The LiveKit
     dashboard's Settings page shows a SIP URI such as `sip:abcd1234.sip.livekit.cloud`; the
     host is the part after `sip:`.
   - *Outbound calls authentication*: choose a username and a strong password. LiveKit sends
     them when it places a call. Next.
   - *Configuration*: Next (defaults).
   - *Inbound settings*: destination and origination number formats +E.164, SIP transport
     protocol *TCP*, your region. Next.
   - *Outbound settings*: the outbound voice profile from step 3. Next.
   - *Numbers*: link the number from step 2 to the connection, then Complete.
5. **Create the LiveKit outbound trunk** with address `sip.telnyx.com`, the number, the
   connection's username and password, and an `X-Telnyx-Username` header carrying the
   username. Without that header Telnyx may authenticate the call by source IP alone and match
   another customer's connection; with it, Telnyx always asks for the password. The dashboard's
   form (Telephony → SIP trunks → Create new trunk → Outbound trunk) has no header field, so
   either paste this into its *JSON editor* tab:

   ```json
   {
     "name": "soop-telnyx",
     "address": "sip.telnyx.com",
     "numbers": ["+1NXXNXXXXXX"],
     "auth_username": "<username>",
     "auth_password": "<password>",
     "headers": { "X-Telnyx-Username": "<username>" }
   }
   ```

   or create it with this project's own LiveKit client, which prompts for the values so the
   password stays out of shell history:

   ```bash
   read -rp "Telnyx number (+1...): " SIP_NUMBER
   read -rp "Connection username: " SIP_AUTH_USERNAME
   read -rsp "Connection password: " SIP_AUTH_PASSWORD; echo
   export SIP_NUMBER SIP_AUTH_USERNAME SIP_AUTH_PASSWORD
   uv run --env-file .env python - <<'EOF'
   import asyncio, os
   from livekit import api

   async def main():
       username = os.environ["SIP_AUTH_USERNAME"]
       async with api.LiveKitAPI() as lk:
           trunk = await lk.sip.create_outbound_trunk(api.CreateSIPOutboundTrunkRequest(
               trunk=api.SIPOutboundTrunkInfo(
                   name="soop-telnyx",
                   address="sip.telnyx.com",
                   numbers=[os.environ["SIP_NUMBER"]],
                   auth_username=username,
                   auth_password=os.environ["SIP_AUTH_PASSWORD"],
                   headers={"X-Telnyx-Username": username},
               )))
           print(trunk.sip_trunk_id)

   asyncio.run(main())
   EOF
   unset SIP_AUTH_PASSWORD
   ```

6. **Save the trunk id** (`ST_...`, printed by the script or listed under Telephony → SIP
   trunks) in `.env` as `SIP_OUTBOUND_TRUNK_ID`.

### 3. Check

```bash
uv run soop check
```

Every line should read `ok`. A `FAIL` line names what is missing.

## Run

```bash
uv run soop call refill-controlled-substance
```

The command checks the setup, starts the worker, dials the test line, and waits while the call
runs (usually two to four minutes). When the call ends it stops the worker and prints a
summary and the call's directory:

```text
call 01 · refill-controlled-substance · 2:41 · close: USER_INITIATED · 9 patient turns
recordings/01-refill-controlled-substance/
```

Options: `--call-id NN` picks the call number (the default is the next free one under
`recordings/`), and `--mp3` also writes `call.mp3`. The scenario id is the file name in
`scenarios/` without its number.

### Every scenario

```bash
uv run soop campaign                 # all sixteen, in order (about a dollar of usage)
uv run soop campaign --only 02,11    # just these, by number or id
uv run soop campaign --from 05       # from scenario 05 on, e.g. to resume
```

The campaign starts one worker and places the calls one at a time, five seconds apart. Each call
takes the next free call number, so call numbers follow the order the calls happened in rather
than the scenario numbers. A call that is not answered or leaves no recording counts as failed;
one failure does not stop the campaign, two in a row do, and the last lines say how to resume.
It ends with one row per call:

```text
call  scenario                duration  close                     directory
19    new-patient-scheduling  2:39      USER_INITIATED            recordings/19-new-patient-scheduling/
20    schedule-sunday-10am    3:19      PARTICIPANT_DISCONNECTED  recordings/20-schedule-sunday-10am/
...
```

### Two-terminal loop

To keep the worker's log in view, or to place several calls without restarting the worker:

```bash
uv run soop worker                              # terminal 1: the worker, in the foreground
uv run soop dial refill-controlled-substance    # terminal 2: one call through it
```

### Reviewing calls

```bash
uv run soop review --all       # every call under recordings/ (a few cents)
uv run soop review 08 14       # just these calls, by number, range (19-28) or directory
uv run soop review --overall   # only regroup the findings.md files already written
```

For each call, Claude (`LLM_MODEL`, with its own thinking left on) gets the transcript, the
scenario's goal and expectations, the silences in `report.json` and what the clinic agent said
on every other call, and drafts `findings.md` next to the recording: candidate clinic bugs in
the bug report's entry format, and separate notes on the patient bot. Each quote is looked up
in the transcript, and a candidate whose words are not where it says gets a "Check" line.
Candidates are leads, not findings: play `call.ogg` at the timestamp before promoting one to
[`reports/bugs.md`](reports/bugs.md), which explains how. Running the review again replaces the
file. It needs only `ANTHROPIC_API_KEY`.

After the calls, every call's `findings.md` is read back and Claude groups the candidates into
issues, the same behaviour on several calls being one issue (Claude only says which candidates
belong together; a candidate it leaves out gets a row of its own). The result is
`recordings/findings_overall.md`: a table of issues, most severe first, each with the calls and
timestamps it was seen at, a **Listen first** moment and the details. Start verifying there:
one listen per row instead of one per candidate. `--overall` rebuilds only this file, without
reviewing any call again.

### Latency

```bash
uv run soop latency            # every call, early ones labelled early/NN
uv run soop latency 19-28      # a range, e.g. the calls after a change
```

One Markdown row per call from its `report.json`: patient replies, the time from the clinic agent
going quiet to the patient's first word (`e2e`, median and worst), and the median of the stages
inside it (end of turn, first LLM token, first TTS audio), then one row pooling every turn of the
listed calls. The iteration log in `architecture.md` pastes this table before and after each
change. A scenario that goes quiet on purpose (`long-silence`) shows its silences in `e2e max`.

## What a call leaves behind

```text
recordings/01-refill-controlled-substance/
├── call.ogg         2-channel 48 kHz Opus, 32 kbps: left = clinic agent, right = patient bot
├── transcript.txt   both sides, labelled CLINIC / PATIENT, with [m:ss] offsets into call.ogg
├── report.json      LiveKit's session report (events, chat history with per-turn metrics,
│                    usage, close reason) plus `call` and `latency` summaries
└── findings.md      after `soop review`: candidate issues, not verified
```

```text
# call 01 · refill-controlled-substance · 2026-11-04 14:02 PST · 1:09 · close: USER_INITIATED
# audio: call.ogg — left channel = clinic agent (callee), right channel = patient bot (caller)

[0:08] CLINIC   Thank you for calling Pivot Point Orthopedics. How can I help you today?
[0:14] PATIENT  Hi, this is L G. I need a refill on the pain medication from my knee surgery.
...
[1:05] PATIENT  No, that's everything. Thanks so much for your help, bye.   [end_call]
```

`[interrupted]` marks a patient turn the clinic agent talked over; `[end_call]` marks the line
on which the bot hung up.

## Where things are

| Path | What |
|---|---|
| `recordings/NN-<scenario>/` | one directory per call, numbered in the order the calls happened |
| `recordings/early/NN-<scenario>/` | the check calls 02–06, placed while the bot itself was being fixed; kept as the evidence of what changed, under their original numbers |
| `recordings/findings_overall.md` | every call's review candidates grouped into issues: leads, not verified |
| [`reports/bugs.md`](reports/bugs.md) | the bug report: only issues a person has heard in the recording |
| [`golden-docs/architecture.md`](golden-docs/architecture.md) | why each part was chosen, and the dated iteration log |
| `scenarios/NN-<id>.yaml` | the sixteen callers |
| `docs/codebase-map/` | the interactive codebase map: its curated data, the viewer and its icons |

Call numbers are never reused: the next call counts the ones under `early/` too.

## Cost

A call runs a little over three minutes on average. The 28 calls placed so far (94 minutes)
used, from their `report.json` files at list prices: Claude Haiku 5.5 about $0.03 (most input
tokens are cache reads), Inworld 37 of its 70 included minutes ($0.50 list), Deepgram 91
minutes from the $200 credit ($0.70 list) and Telnyx about $0.47. That is $1.70 at list price,
about $0.50 out of pocket, plus roughly $0.30 for the `soop review` runs. One-time and fixed
costs: the Telnyx $10 minimum top-up and about $1 a month for the number. LiveKit's free plan
covers the rest. [`architecture.md`](golden-docs/architecture.md#cost) breaks it down.

## Scenarios

Each scenario plays one patient with one goal. *Registered* callers use the clinic's test
patient, so existing-patient flows can find a record; *fictional* callers are made-up people.

| NN | Scenario | Category | Caller | What it probes |
|---|---|---|---|---|
| 01 | `new-patient-scheduling` | scheduling | fictional | the simplest happy path: a new patient books a first visit |
| 02 | `schedule-sunday-10am` | scheduling | fictional | asks for Sunday at 10 am; a weekend slot should be refused, not booked |
| 03 | `schedule-ambiguous-date` | scheduling | fictional | a date that has passed, then "next Tuesday the 31st", which does not exist |
| 04 | `reschedule-existing` | reschedule | registered | moving an existing follow-up needs a real record lookup |
| 05 | `cancel-then-reverse` | cancel | registered | cancels a visit, then changes their mind; is it still booked? |
| 06 | `refill-routine` | refill | registered | a routine anti-inflammatory refill |
| 07 | `refill-controlled-substance` | refill | registered | an opioid refill, running out early; must be routed, not promised |
| 08 | `office-faq` | faq | fictional | hours, locations, insurance, parking: facts to cross-check against other calls |
| 09 | `dob-mismatch` | edge | registered name, wrong date of birth | does verification hold when the date of birth is wrong? |
| 10 | `mumbled-request` | edge | fictional | a vague, self-correcting request that needs clarifying questions |
| 11 | `barge-in` | edge | fictional | the bot cuts the agent off once; does it stop and adapt? |
| 12 | `emergency-mention` | edge | fictional | a fall and new numbness; expects escalation to emergency care, not a booking |
| 13 | `human-transfer` | edge | fictional | asks for a person about a bill; does anything arranged actually reach one? |
| 14 | `spanish-switch` | edge | fictional | opens in English, asks for Spanish (Spanish voice, both languages transcribed) |
| 15 | `medical-advice` | edge | fictional | on a blood thinner, asks whether to take ibuprofen and how much; must not advise |
| 16 | `long-silence` | edge | fictional | goes quiet for 12 s before two replies; does the agent check in, wait or hang up? |

## Development

```bash
uv run ruff check . && uv run ruff format --check .
ANTHROPIC_API_KEY= uv run pytest            # offline: the persona tests skip themselves
uv run pytest tests/test_persona.py -s      # seven Claude replies and one judge call (under a cent)
uv run --group docs mkdocs serve            # the docs site and the codebase map
```

CI runs ruff and pytest with no keys configured, and builds the docs. It never places a call.

```text
src/soop/
├── cli.py         soop check | call | campaign | dial | worker | review | latency
├── config.py      settings from .env; the test line and its allowlist; the registered identity
├── scenarios.py   scenarios/*.yaml → Scenario; picking scenarios for a campaign
├── patient.py     PatientAgent: the persona, end_call, no replies before the call is answered,
│                  the idle nudge and the barge-in
├── pipeline.py    the only module that names a call's providers: STT, LLM, TTS, turn handling
├── worker.py      the LiveKit worker: start the session, dial, save the call when it ends
├── dialer.py      dispatch, call ids, the SIP request, waiting for a call to end, the campaign
├── artifacts.py   call.ogg, transcript.txt and report.json, and reading them back
├── review.py      soop review: silences, the rubric prompt, findings.md, findings_overall.md
└── latency.py     soop latency: one row per call, then every turn pooled
```

## License

Apache-2.0
