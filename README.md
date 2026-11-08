# soop

A patient simulator for testing a clinic's AI phone agent. soop phones the agent's test line,
plays a patient with a goal, and keeps a two-sided recording, a timestamped transcript and a
latency report of every call, so the agent's bugs can be cited by timestamp.

## Features

- **One command per call.** `uv run soop call <scenario>` starts the worker, dials, holds the
  conversation, hangs up and saves the call, and `uv run soop campaign` runs every scenario.
- **Calls one number, for a bounded time.** The only destination is the test line,
  +1-805-439-8008, a code constant no flag or environment variable can change, and ringing stops
  at 30 s and a call at 5 minutes.
- **Sounds like a caller, not a script.** It lets the clinic agent greet first, answers in a
  sentence or two, reveals details only when asked, steers toward its goal and hangs up itself.
- **Handles dead air.** After 20 s of silence it asks "Hello? Are you still there?", and after
  another 20 s it says goodbye and hangs up.
- **Tests the edges on purpose.** A scenario can talk over the clinic agent (`barge_in`), go
  quiet before a reply (`pause_before_reply_seconds`) or switch to Spanish (`language: es` with
  a Spanish `voice`).
- **Sixteen scenarios, one YAML file each.** Each is a persona with a goal and what a correct
  agent should do, across scheduling, cancelling, refills, office questions and edge cases
  ([table](#scenarios)).
- **Evidence for every call.** `recordings/NN-<scenario>/` gets a two-channel `call.ogg`, a
  `transcript.txt` timed against it and a `report.json` with per-turn latency.
- **Latency you can compare.** `uv run soop latency` prints one row per call and one pooling
  every turn, so a pipeline change is judged on the calls before and after it.
- **Pipeline mode, no speech-to-speech.** Deepgram Flux, Claude Haiku 5.5 and Inworld TTS-2 Flash
  run as separate stages on LiveKit Agents, and
  [`golden-docs/architecture.md`](golden-docs/architecture.md) explains each choice.
- **Bug leads, then a curated report.** `uv run soop review` has Claude draft candidate issues
  for each call, and only issues a person has heard go into [`reports/bugs.md`](reports/bugs.md).

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/); `ffmpeg` only for `--mp3`.
- A [LiveKit Cloud](https://cloud.livekit.io) project; the free Build plan is enough.
- A [Telnyx](https://telnyx.com) account at the Paid level ($10 minimum top-up).
- API keys for [Anthropic](https://console.anthropic.com),
  [Deepgram](https://console.deepgram.com) and [Inworld](https://platform.inworld.ai).

## Quick start

### 1. Install and add your keys

```bash
uv sync
cp .env.example .env
```

Fill in `.env`; [`.env.example`](.env.example) describes every variable. The LiveKit URL, key and
secret are under Settings → API keys in the LiveKit dashboard.

### 2. Connect Telnyx to LiveKit (one time)

LiveKit's own phone numbers can't dial out, so calls leave through a LiveKit outbound SIP trunk
to Telnyx. [`golden-docs/telnyx-setup.md`](golden-docs/telnyx-setup.md) walks through buying a
number, creating the Telnyx SIP connection and creating the trunk. It ends with the trunk id
(`ST_...`) saved in `.env` as `SIP_OUTBOUND_TRUNK_ID`.

### 3. Check, then place a call

```bash
uv run soop check
uv run soop call refill-controlled-substance
```

`soop check` should print `ok` on every line; a `FAIL` line names what is missing. `soop call`
then starts the worker, dials the test line and waits while the call runs, usually two to four
minutes. The scenario id is the file name in `scenarios/` without its number. When the call ends
it stops the worker and prints a summary and the call's directory, as it did for call 13:

```text
call 13 · refill-controlled-substance · 1:28 · close: USER_INITIATED · 7 patient turns
recordings/13-refill-controlled-substance/
```

## More commands

| Command | What it does |
|---|---|
| `uv run soop call <scenario> [--call-id NN] [--mp3]` | One call. `--call-id` picks its number (default: the next free one); `--mp3` also writes `call.mp3` |
| `uv run soop campaign [--only 02,11] [--from 05]` | One call per scenario through one worker, five seconds apart (about a dollar for all sixteen). Two failures in a row stop it, and its last lines say how to resume |
| `uv run soop worker`, then `uv run soop dial <scenario>` | `soop call` split over two terminals, so the worker's log stays in view and several calls share one worker. `dial` takes the same options as `call` |
| `uv run soop review --all` (or `08 14`, `19-28`, `--overall`) | Claude drafts each call's `findings.md`, then groups them into `recordings/findings_overall.md`. A few cents, and needs only `ANTHROPIC_API_KEY`. `--overall` regroups without reviewing calls again |
| `uv run soop latency [19-28]` | One row per call from its `report.json`, then every turn pooled. Offline |

Review output is leads, not findings: play `call.ogg` at a candidate's timestamp before
promoting it to [`reports/bugs.md`](reports/bugs.md), whose header explains how. Running the
review again replaces its files.

## What a call leaves behind

```text
recordings/13-refill-controlled-substance/
├── call.ogg         2-channel 48 kHz Opus, 32 kbps: left = clinic agent, right = patient bot
├── transcript.txt   both sides, labelled CLINIC / PATIENT, with [m:ss] offsets into call.ogg
├── report.json      LiveKit's session report (events, chat history with per-turn metrics,
│                    usage, close reason) plus `call` and `latency` summaries
└── findings.md      after `soop review`: candidate issues, not verified
```

In `transcript.txt`, `[interrupted]` marks a patient turn the clinic agent talked over, and
`[end_call]` marks the line on which the bot hung up.

## Where things are

| Path | What |
|---|---|
| `recordings/NN-<scenario>/` | one directory per call, numbered in the order the calls happened |
| `recordings/early/NN-<scenario>/` | the check calls 02–06, placed while the bot itself was being fixed; kept as the evidence of what changed, under their original numbers |
| `recordings/findings_overall.md` | every call's review candidates grouped into issues: leads, not verified |
| [`reports/bugs.md`](reports/bugs.md) | the bug report: only issues a person has heard in the recording |
| [`golden-docs/architecture.md`](golden-docs/architecture.md) | why each part was chosen, and the dated iteration log |
| [`golden-docs/telnyx-setup.md`](golden-docs/telnyx-setup.md) | the one-time Telnyx → LiveKit trunk setup |
| `scenarios/NN-<id>.yaml` | the sixteen callers |
| `docs/codebase-map/` | the interactive codebase map: its curated data, the viewer and its icons |

Call numbers are never reused: the next call counts the ones under `early/` too.

## Cost

The 28 calls so far (94 minutes) came to about $1.70 at list prices, about $0.50 out of pocket,
plus roughly $0.30 for the `soop review` runs. Fixed costs are Telnyx's $10 minimum top-up and
about $1 a month for the number; LiveKit's free plan covers the rest.
[`architecture.md`](golden-docs/architecture.md#cost) breaks it down.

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
node --test 'tests/js/*.test.mjs'           # the codebase map's viewer (Node 24)
```

CI runs ruff and pytest with no keys configured, runs the codebase map's Node tests and checks
its precomputed layout, and builds the docs. It never places a call.

The module map is in [`CLAUDE.md`](CLAUDE.md) and
[`golden-docs/architecture.md`](golden-docs/architecture.md#the-system).

## License

Apache-2.0
