# soop

A patient simulator for testing a clinic's AI phone agent. soop places real phone calls to the
agent's test line, plays a realistic patient with a goal, and keeps a two-sided recording, a
timestamped transcript and a latency report of every call, so bugs can be found, cited by
timestamp, and fixed.

## Features

- **One command per call.** `uv run soop call <scenario>` starts the voice worker, dials, holds
  the conversation, hangs up and writes the call to `recordings/`.
- **Calls one number only.** The destination is the designated test line, +1-805-439-8008. It is
  a constant checked against a one-entry allowlist when the code loads and again when each call
  is placed; the clinic's production line is refused by name. There is no option or environment
  variable that changes it.
- **Behaves like a caller, not a script.** The bot lets the clinic agent greet first, answers in
  one or two spoken sentences, reveals details only when asked, stops talking when interrupted,
  steers toward its goal, then says goodbye and hangs up itself.
- **Scenarios are files.** Each `scenarios/NN-<id>.yaml` holds a persona (facts it reveals when
  asked, steps it works through, reactions, a hidden truth), the goal, and what a correct clinic
  agent should do. Existing-patient scenarios use the registered test identity.
- **Evidence for every call.** `recordings/NN-<scenario>/` gets `call.ogg` (left channel = clinic
  agent, right channel = patient bot), `transcript.txt` with `[m:ss]` offsets that match the
  audio, and `report.json` (the full session report plus per-turn latency).
- **Pipeline mode.** Deepgram Flux speech-to-text, Claude Haiku 5.5, Inworld TTS-2 Flash, on
  LiveKit Agents 1.8, with `.env` switches for Claude Sonnet, AssemblyAI and Cartesia. No
  speech-to-speech models. [`golden-docs/architecture.md`](golden-docs/architecture.md) explains
  every choice.
- **Bounded calls.** Ringing is capped at 30 s, each call at its scenario's `max_minutes` (never
  more than 5), and Ctrl+C hangs up before it exits.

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
runs (usually one to three minutes). When the call ends it stops the worker and prints a
summary and the call's directory:

```text
call 01 · refill-controlled-substance · 2:41 · close: USER_INITIATED · 9 patient turns
recordings/01-refill-controlled-substance/
```

Options: `--call-id NN` picks the call number (the default is the next free one under
`recordings/`), and `--mp3` also writes `call.mp3`. The scenario id is the file name in
`scenarios/` without its number.

### Two-terminal loop

To keep the worker's log in view, or to place several calls without restarting the worker:

```bash
uv run soop worker                              # terminal 1: the worker, in the foreground
uv run soop dial refill-controlled-substance    # terminal 2: one call through it
```

## What a call leaves behind

```text
recordings/01-refill-controlled-substance/
├── call.ogg         2-channel 48 kHz Opus, 32 kbps: left = clinic agent, right = patient bot
├── transcript.txt   both sides, labelled CLINIC / PATIENT, with [m:ss] offsets into call.ogg
└── report.json      LiveKit's session report (events, chat history with per-turn metrics,
                     usage, close reason) plus `call` and `latency` summaries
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

## Development

```bash
uv run ruff check . && uv run ruff format --check .
ANTHROPIC_API_KEY= uv run pytest            # offline: the persona test skips itself
uv run pytest tests/test_persona.py -s      # one Claude turn and one judge call (fractions of a cent)
```

CI runs ruff and pytest with no keys configured. It never places a call.

```text
src/soop/
├── cli.py         soop check | call | dial | worker
├── config.py      settings from .env; the test line and its allowlist; the registered identity
├── scenarios.py   scenarios/*.yaml → Scenario
├── patient.py     PatientAgent: the persona, end_call, no replies before the call is answered
├── pipeline.py    the only module that names providers: STT, LLM, TTS, turn handling
├── worker.py      the LiveKit worker: start the session, dial, save the call when it ends
├── dialer.py      dispatch, call ids, the SIP request, waiting for the call to end
└── artifacts.py   call.ogg, transcript.txt and report.json
```

## License

Apache-2.0
