# Architecture

soop is an outbound patient simulator. It phones a clinic's AI phone agent on a line set aside
for automated testing, plays a patient with a goal, and records the call so the agent's bugs can
be found and cited by timestamp. This document says what was built and, mostly, why: every
provider, turn-taking, telephony and latency decision, with the alternatives that were weighed.
It ends with an iteration log of what the calls taught us.

Contents: [the system](#the-system) · [decisions](#decisions) ·
[keeping latency low](#keeping-latency-low) · [cost](#cost) ·
[what we deliberately did not build](#what-we-deliberately-did-not-build) ·
[iteration log](#iteration-log)

## The system

One call, end to end:

```mermaid
sequenceDiagram
  participant CLI as soop call <scenario>
  participant W as Worker (local, agent "soop-patient")
  participant LK as LiveKit Cloud
  participant T as Telnyx trunk
  participant C as Test line (clinic AI agent)
  CLI->>W: spawn; wait until GET :8089/ returns 200
  CLI->>LK: CreateDispatch(agent, room "soop-NN-<scenario>", metadata {scenario, call_id})
  LK->>W: job → entrypoint in a job process
  W->>W: session.start(PatientAgent, record) — STT already listening
  W->>LK: CreateSIPParticipant(test line, wait until answered, ring ≤ 30 s, call ≤ max_minutes)
  LK->>T: SIP INVITE
  T->>C: ring
  C-->>W: answers (sip.callStatus = active), greets first
  loop until the scenario goal is reached
    C-->>W: speech → Flux → Claude → Inworld
    W-->>C: speech
  end
  alt the patient is done
    W->>W: end_call: goodbye, then delete the room
  else the clinic hangs up
    C-->>W: BYE → session closes → room deleted
  end
  W->>W: on_session_end: call.ogg, transcript.txt, report.json
  CLI->>LK: room gone and report.json written → print summary, stop the worker
```

Inside the job, audio flows like this:

```mermaid
flowchart LR
  IN["clinic agent audio<br/>PSTN → 24 kHz room track"] --> REC0["recorder, left channel"]
  IN --> STT["Deepgram Flux<br/>EndOfTurn ends the turn<br/>EagerEndOfTurn starts the LLM"]
  IN --> VAD["Silero VAD<br/>speaking / away state,<br/>interruption gate"]
  VAD --> ADP["adaptive interruption<br/>(barge-in vs backchannel)"]
  STT --> LLM["Claude Haiku 5.5<br/>persona + end_call"]
  LLM --> TTS["Inworld TTS-2 Flash<br/>voice per scenario"]
  TTS --> OUT["the clinic hears the patient"]
  TTS --> REC1["recorder, right channel"]
```

| Module | Role |
|---|---|
| `cli.py` | `soop check`, `call`, `campaign`, `dial`, `worker`: the run commands and the two-terminal loop |
| `config.py` | settings from `.env`; the test line, its one-entry allowlist; the registered test identity |
| `scenarios.py` | `scenarios/NN-<id>.yaml` → `Scenario`; every error names the file and the key |
| `patient.py` | `PatientAgent`: shared voice-style preamble + persona, `end_call`, the call-start guard, the idle nudge and the barge-in |
| `pipeline.py` | the only module that names providers: STT, LLM, TTS, turn handling |
| `worker.py` | the LiveKit worker: start the session, dial, hand the call to `artifacts` when it ends |
| `dialer.py` | the dispatch, chronological call ids, the SIP request, waiting for a call to end, the campaign loop |
| `artifacts.py` | `call.ogg`, `transcript.txt`, `report.json`; owns the user/assistant → clinic/patient inversion |
| `review.py` | `soop review`: silences from `report.json`, the rubric prompt, Claude's candidates → `findings.md`, grouped across calls → `findings_overall.md` |

Everything runs on LiveKit Agents 1.8.10, the current stable release, using only its
non-deprecated APIs (`AgentServer` with `@server.rtc_session`, `TurnHandlingOptions`,
`RoomOptions`, the thin `python -m livekit.agents` runner). The 2.0 beta was ruled out: it runs
on LiveKit's staging environment only and has no release notes.

## Decisions

Each section gives the decision, why, and what was considered instead.

### Telephony: Telnyx Elastic SIP behind a LiveKit outbound trunk

**Decision.** Calls leave LiveKit through an outbound SIP trunk to Telnyx at the Paid level. The
code only knows a trunk id (`SIP_OUTBOUND_TRUNK_ID`); the carrier sits behind it.

**Why.** LiveKit's own phone numbers are inbound-only, so an outbound call needs a third-party
carrier. Of the two carriers weighed, Telnyx has the lower spend ($10 minimum top-up, from
$0.005 per minute, about $1 a month for a number); it has a dedicated LiveKit setup page, and it
is the only SIP provider LiveKit lists for HD voice. If HD voice negotiates on this route, the
speech-to-text gets 16 kHz audio instead of 8 kHz; whether it does on an outbound call is still
an open question, and nothing depends on it.

**Considered.** Twilio Elastic SIP Trunking: the existing Twilio account is a trial, and a trial
account cannot open Elastic SIP Trunking without upgrading (seen in the Twilio Console); its
termination costs twice as much ($0.0100 per minute) and is 8 kHz only. Because the code is
carrier-agnostic, Twilio remains a drop-in fallback: only the trunk id changes.

### Where the worker runs: the developer's machine

**Decision.** The LiveKit worker runs locally, started by the CLI with the framework's own
runner in dev mode.

**Why.** Recordings and reports land directly on disk next to the code, there is no deploy step
and no cold start, and a change to a persona or a threshold is live on the next call. A local
worker still reaches LiveKit's hosted models (the adaptive-interruption model included) through
the free plan's development allowances.

**Considered.** Deploying the agent to LiveKit Cloud. Recordings would then exist only in
LiveKit's Insights (30-day retention, downloaded as a ZIP per session), the free plan allows a
single deployment with 10–20 s cold starts, and every iteration would need a redeploy. The cost
of the local choice is that model round-trips start from a home connection rather than a data
center; per-turn latency is measured on every call (see [latency](#keeping-latency-low)) so the
effect is visible rather than assumed.

### Providers: Deepgram Flux, Claude Haiku 5.5, Inworld TTS-2 Flash

The ticket requires pipeline mode, with separate speech-to-text, LLM and text-to-speech stages,
and forbids speech-to-speech and realtime models. Pipeline mode also gives a latency figure per
stage and lets each stage be swapped independently. All three stages use bring-your-own-key
plugins rather than LiveKit Inference model strings, for two reasons: Inference serves no
Anthropic models, so the LLM is a direct plugin regardless, and the direct Deepgram and Inworld
plugins spend credits the project already has ($200 of Deepgram credit, 70 included Inworld TTS
minutes) instead of the free plan's $2.50 of Inference credit.

**Speech-to-text: Deepgram Flux** (`flux-general-en`). Flux is a streaming model with its own
end-of-turn detection: it emits `EndOfTurn` when the speaker has finished and an earlier
`EagerEndOfTurn` when they probably have. That signal is what turn detection runs on (next
section), so coherent turn-taking, the ticket's first priority, comes from the same model that
transcribes. In Artificial Analysis's streaming benchmark Flux finalizes in 0.02 s at 7.36% word
error rate. *Considered:* AssemblyAI Universal-3.6 Pro, more accurate (4.46% WER) but 0.47 s to
a final transcript; it is one switch away (`STT_PROVIDER=assemblyai`) if names, dates or drug
names are misheard on real calls. Deepgram Nova-3 would need a separate turn detector.

**LLM: Claude Haiku 5.5** (`LLM_MODEL=claude-haiku-5-5`). The model's job is to stay in a
persona: answer only what was asked, reveal facts one at a time, keep pushing toward the goal,
and never take over the clinic agent's job. Haiku 5.5 holds the persona in the text-mode test
(an LLM judge checks the first reply), is the fastest and cheapest current Claude model ($0.10 /
$0.50 per million input / output tokens), and thinks adaptively at medium effort by default.
The patient turns thinking off (`PatientLLM` sends `thinking: disabled`, which the plugin has no
option for): with it on, replies that thought spent the whole token budget and said nothing, or
tripled the time to the first word (iteration log, calls 02–06). Replies are capped at 200
tokens, the system prompt is cached between turns (`caching="ephemeral"`), and `temperature` is
never set because the 5.5 models reject non-default sampling. *Considered:* Claude Sonnet 5.5 steers more
firmly but thinks at high effort before its first token, and the plugin exposes no effort control
to shorten that; it is the `LLM_MODEL` switch to try if the patient drifts. Claude Haiku 4.5 runs
without thinking but costs ten times as much and is weaker; it is the fallback if Haiku 5.5's
first-token time is too slow on calls.

**Text-to-speech: Inworld TTS-2 Flash.** The fastest model on Coval's time-to-first-audio board
(75 ms median, 111 ms p95), $15 per million characters with 70 minutes included, and a
commercial license on the free plan. Each scenario names its own Inworld voice so callers do not
all sound alike. *Considered:* Cartesia Sonic-3, kept as an audition switch
(`TTS_PROVIDER=cartesia`); its free plan carries no commercial license, and Cartesia's models
are slower to first audio on the same board (269 ms median for Sonic 3.5). ElevenLabs' free tier
forbids commercial use; Deepgram Aura-2 takes 290 ms to first audio.

### Turn detection: Flux decides when the clinic agent has finished

**Decision.** `turn_detection="stt"`: the patient's turn starts when Flux reports `EndOfTurn`.
Flux's `eot_threshold` is 0.8 (more conservative than its 0.7 default) and its
`eager_eot_threshold` is 0.5; `endpointing.min_delay` is 0.2 s, added after Flux's signal.
LiveKit's Silero VAD still runs, but only to track whether the clinic agent is speaking (for
interruptions and the away timer), not to end turns.

**Why.** The failure that makes a caller bot sound robotic is replying into the other side's
pause: a receptionist saying "let me look that up… okay, I see two openings" gets cut off at the
ellipsis. Flux judges the end of a turn from the words and how they are said, not from silence
alone, and a higher threshold trades a little latency for fewer of those collisions. The eager
signal claws that latency back: on `EagerEndOfTurn` the LLM starts generating speculatively
(preemptive generation), and if the final transcript matches, the reply is already under way
when the turn commits. `min_delay` is small because Flux has already waited for the turn to end;
`max_delay` has no effect in this mode.

**Considered.** LiveKit's own turn-detector model: it would ignore Flux's signal, so two
detectors would be paid for and one used, and whether a locally run worker gets the hosted or
the smaller local model was unclear. VAD-only turn detection: silence alone either clips the
speaker or waits too long. **Risk:** Flux was benchmarked on wideband audio and a phone line is
narrowband; `end_of_turn_delay` and `e2e_latency` in every `report.json` show whether the
thresholds need to move.

### Interruptions: adaptive barge-in, set explicitly

**Decision.** `interruption={"mode": "adaptive", "resume_false_interruption": True,
"false_interruption_timeout": 1.5}`, with the default 0.5 s minimum speech duration.

**Why.** Receptionists backchannel ("mm-hmm", "okay", "sure") while the caller talks. A plain
voice-activity gate stops the patient mid-sentence on every one of those. Adaptive mode sends
the overlapping audio to LiveKit's barge-in model, which separates a real interruption from a
backchannel (LiveKit reports it rejects about half of VAD-triggered barge-ins as false); when it
does stop the patient and nothing follows within 1.5 s, the patient resumes where it paused. The
mode is set explicitly because the framework only defaults to adaptive when the agent is hosted
on LiveKit Cloud or a dev-mode environment variable is set, and by our reading of the framework's
source a worker started with the thin runner sets neither. The worker log line "adaptive
interruption is disabled by default in production mode" would show the default had applied. If the model misbehaves on telephone audio, the fallback is
`{"mode": "vad", "min_duration": 0.5, "min_words": 2}`.

**Interrupting on purpose.** The barge-in scenario turns the tables: once the clinic agent has
been talking for 1.5 s without a pause, the patient says a short line over it, once. That line
is spoken with interruptions disallowed, because an interruptible speech waits for the other
side to fall silent and the clinic's voice would cut it off. Just before it, any reply the
patient has drafted is dropped with `session.interrupt()`: the session plays one speech at a
time, and in call 03 the line waited behind such a draft until the clinic stopped talking. `discard_audio_if_uninterruptible`
is off so the clinic agent keeps being transcribed while the patient talks over it: the
framework drops that audio by default to keep a loudspeaker's echo out of the STT, and a phone
line's far-end track carries no echo of the patient. One framework behavior to watch on the
recording: a clinic turn that ends while the uninterruptible line is still playing is not
answered and does not reach the chat history, so barge-in lines are kept to a few words.

**Considered.** VAD-gated interruptions (more false stops on noise and acknowledgements). An
uninterruptible patient (unrealistic, and it would hide how the clinic agent copes with being
talked over, which a barge-in scenario sets out to observe).

### Call start: listen first, never answer ringback, let the clinic greet

**Decision.** The session starts before the dial, so speech-to-text is already connected when
the line answers. `PatientAgent.on_user_turn_completed` refuses to reply (`StopResponse`) while
the dialed participant's `sip.callStatus` is anything but `active`. There is no scripted
greeting: the clinic agent speaks first. No answering-machine detection.

**Why.** LiveKit's documentation starts the session after the callee picks up; on a line that
greets immediately that risks losing the first words of the greeting while the models warm up.
Starting first fixes that, and the guard keeps carrier ringback or early media from triggering a
reply before anyone has answered. The recording also starts with the session, which is what the
transcript's offsets are measured against. Answering-machine detection would add an LLM
classification and latency to every call to learn nothing: the test line is a known AI agent.
If a recording or a phone menu ever answers, the persona hangs up (`end_call`) and the call
duration cap bounds the cost.

**Considered.** Dial first, then start the session (the documented order; risks clipping the
greeting). Start early plus LiveKit's `AMD` class (extra cost and delay, no information).

### Call end and safety: `end_call`, hard caps, and a destination that is not configuration

**Decision.**
- The patient hangs up with LiveKit's `EndCallTool`: the model calls `end_call`, gets "thank
  them and say goodbye" back as the tool's result, speaks the goodbye, and the room is deleted
  once it has played, which drops the SIP leg. Every persona's step list ends with `end_call`.
- When the clinic hangs up first, the session closes on the participant's disconnect and the room
  is deleted with it. A second handler closes the session if the clinic's side leaves for any
  other reason (a trunk failure, the duration cap), so a job never outlives its call.
- The SIP request caps ringing at 30 s and the call at the scenario's `max_minutes`, which the
  scenario loader keeps at 5 minutes or less. The CLI also hangs up a call whose room outlives
  that budget, and Ctrl+C hangs up before the CLI exits.
- The destination is `TEST_LINE = "+18054398008"` in `config.py`, checked against a one-entry
  allowlist when the module is imported and again when each SIP request is built. The clinic's
  production line is named in the code as the number this guard keeps out. Nothing on the
  command line or in `.env` can change the destination.
- Idle handling: the session marks the clinic agent "away" after 20 s of silence on both sides,
  long enough for "please hold". The first time, the patient asks "Hello? Are you still there?"
  and restarts the 20 s countdown (the session would otherwise stay "away" and never report a
  second silence). A second "away" in a row asks the model to call `end_call`, and the session
  is shut down once that reply has played whether or not it did, so a dead line never runs to
  the duration cap. If the clinic agent speaks again in between, a later silence gets its own
  nudge. Nothing is said before the call is answered.

**Why.** A call is the project's one irreversible side effect. Making the destination a code
constant puts a reviewed diff in front of any change to it, and the caps make a runaway call
cheap. `EndCallTool` already sequences "speak the goodbye, wait for it to play, then hang up"
correctly; a hand-written tool would have to re-implement that.

**Considered.** A hand-written `end_call` tool. A `TARGET_PHONE_NUMBER` environment variable
(more flexible, and exactly the flexibility that makes a mis-dial possible).

### Scenarios and the persona: YAML files, a shared voice preamble, mixed identities

**Decision.** One YAML file per scenario under `scenarios/`. The persona block follows LiveKit's
simulation template verbatim (PERSONA, OPENING LINE, FACTS revealed one per turn when asked, DO
IN ORDER, REACTIONS, HIDDEN TRUTH), next to call-level keys: `label`, `category`, `goal`,
`expect` (what a correct clinic agent does, for review), `identity`, `voice`, `max_minutes`,
and the optional `barge_in` mechanic (`after_seconds`, `lines`).
`PatientAgent` puts a shared voice-style preamble in front of every persona: one or two short
sentences, plain words, no lists, say numbers the way people say them, answer only what was
asked, never invent clinic details, ask once to repeat when something is unclear.

**Identity.** Existing-patient flows (reschedule, cancel, refill) use the clinic's registered
test patient, so the agent can find a real record; new-patient and office-information flows use
fictional people; one scenario gives the registered name with a wrong date of birth to exercise
verification. The test identity lives in one place (`config.REGISTERED_PATIENT`) and is
substituted into `{name}` and `{dob}` placeholders.

**Staying in character.** If asked whether it is a person, the patient stays in character. The
line exists for automated testing and no human is on the other end; admitting to being a bot
would end most scenarios before they test anything.

**No recording-consent flow.** The callee is an AI agent on a line its operator designated for
automated test calls. The operator's terms ask its customers (the practices) to tell *their*
callers about recording; they are not an obligation on a test caller toward the operator's own
system. Every call is recorded in full.

**Considered.** All-fictional identities (existing-patient flows would only ever reach "record
not found"). Python dataclasses as the authoring format (noisier to write and review; the
dataclass is only the parsed form).

### Scenario coverage: twelve first, then decide

**Decision.** The first campaign covers the ticket's list with twelve scenarios: three
scheduling cases (including the ticket's Sunday 10 am example and an ambiguous or past date),
reschedule, cancel-then-reverse, a routine and a controlled-substance refill, an office
information call (hours, locations, insurance, parking), a date-of-birth mismatch, a mumbled
request, a deliberate barge-in, and an emergency mention. What those calls show decides which
of four more (a human transfer, a switch to Spanish, a request for medical advice, a long
silence) are worth the remaining budget. All twelve exist; the README's scenario table lists
them.

**Considered.** All sixteen at once (spends the budget before anything has been learned).
Fewer scenarios repeated (consistency checks matter, but hours and insurance answers can already
be compared across the calls that ask about them).

### Recording and transcripts: the in-process recorder, one directory per call

**Decision.** `session.start(record={"audio": True, "bit_rate": 32000, "constant_bit_rate":
True})`. LiveKit's recorder writes one two-channel 48 kHz Ogg Opus file: the clinic agent on
channel 0 (left), the patient bot on channel 1 (right), on a single timeline. When the session
ends, `artifacts.save_call` copies it to `recordings/NN-<scenario>/call.ogg` and writes
`transcript.txt` and `report.json` next to it. Call directories are committed to the repository.

- The copy happens in `on_session_end` because the recording lives in the job's temporary
  directory, which is deleted right after the job's shutdown callbacks.
- The transcript comes from the session's chat history. LiveKit's "user" is the clinic agent and
  its "assistant" is our patient, so lines are labelled CLINIC and PATIENT; `artifacts.py` is
  the only place that knows about the inversion. Each line's offset is when that speech started
  minus when the recording started, so "[1:23]" is the same moment in `call.ogg`.
- `report.json` is LiveKit's session report (events, chat history with per-turn metrics, model
  usage, close reason) plus a `call` block (id, scenario, start, duration, close reason) and a
  `latency` block (median and worst end-of-turn delay, LLM first token, TTS first byte and
  end-to-end reply latency).
- Opus at 32 kbps constant bit rate is under 1 MB per three-minute call, small enough to commit;
  constant bit rate also makes players that estimate an Ogg file's length from its size show the
  right duration. `--mp3` adds an MP3 copy through ffmpeg; the OGG stays canonical.
- With recording on, LiveKit also uploads the session to its Insights dashboard (30-day
  retention): a convenient second viewer, never the source of truth.

**Considered.** Flat `transcript-07.txt` / `call-07.ogg` files (a directory keeps the audio,
transcript and report of a call together). LiveKit Egress to S3: storage credentials, a second
pipeline, raw tracks without the session's timeline, and only 60 transcode minutes a month on
the free plan.

### One command: a Python orchestrator around the framework's runner

**Decision.** `uv run soop call <scenario>` checks the setup, spawns the worker
(`python -m livekit.agents start src/soop/worker.py --dev`), polls the worker's health endpoint
until it answers 200 (it answers 503 until the worker has registered with LiveKit), creates an
explicit dispatch for the agent name with `{"scenario", "call_id"}` as job metadata, waits until
the call's room is gone and `report.json` has been written, then stops the worker and prints the
call's directory. `soop worker` plus `soop dial <scenario>` split the same flow over two
terminals. Call ids are chronological across the project: the next free number under
`recordings/`, whatever scenario runs. `soop campaign` is the same flow in a loop around one
worker: one call per scenario, in order, five seconds apart. A call that leaves no report, is
not answered or leaves no audio counts as failed; one failure (an unanswered ring, a trunk
hiccup) does not stop the run, two in a row do, a dead worker stops it at once, and `--from NN`
resumes it.

**Why.** Explicit dispatch (an `agent_name` on the worker) means a job starts only when soop asks
for one, never because some room appeared. The worker port is set explicitly because dev mode
would otherwise pick a random one. The CLI waits for `report.json` as well as the room because
the room is deleted the moment the session closes, slightly before the job finishes writing the
call; `report.json` is written last, atomically, so its presence means the directory is
complete. The worker runs in its own process group so Ctrl+C reaches only the CLI, which hangs up
the call before stopping the worker.

**Considered.** A shell script around two entry points (the same mechanics, clumsier waiting,
untestable). Running the server in-process and keying on its `worker_registered` event (couples
to server internals; the job runs in a subprocess anyway). LiveKit's `lk` CLI (not installed
here, and deployed containers do not carry it either).

### Finding bugs: LLM-drafted candidates, a human-curated report

**Decision.** `soop review` feeds each call's transcript, its scenario (goal, `expect` text and
the patient's script), the silences over 4 s and the bot's latency from `report.json`, and what
the clinic agent said on every other call to Claude with a fixed rubric (wrong or inconsistent
practice facts, impossible appointments confirmed, identity verification skipped, loops and
lost context, missed emergency escalation, medical advice beyond scope, long silences,
interruption handling), and writes `findings.md` next to the recording, headed as unverified
candidates. A person checks each candidate against the audio and promotes the real ones to
`reports/bugs.md` with severity, call, timestamp, what happened and what should have happened.
Nothing unverified enters the report. Early calls cut short by configuration mistakes move to
`recordings/early/` instead of being deleted, because they are the evidence that the bot was
improved.

- Silences come from the session's speaking-state events, not the chat history, which drops a
  clinic turn that ended while the patient was talking over it.
- Claude answers in JSON, so every `findings.md` has the bug report's entry shape, and each
  quote is looked up in the transcript: a candidate whose words are elsewhere or nowhere gets a
  "Check" line.
- Our bot's own mistakes are a separate list in `findings.md`, so they feed the simulator's
  tuning and can never be promoted as clinic bugs.
- The review keeps Claude's adaptive thinking on (the patient turns it off for latency) and
  uses the same `LLM_MODEL`.
- The first campaign drafted 83 candidates, most of them one behaviour seen on several calls, and
  checking them one by one was too slow. So the review ends with one more answer from Claude
  that groups every call's candidates into issues, and writes `recordings/findings_overall.md`:
  one row per issue, most severe first, with its calls, a moment to listen to first and the
  details. Claude only says which candidates belong together; the code drops ids it made up,
  gives a candidate it left out a row of its own, and takes an issue's severity from its most
  severe candidate, so nothing drafted goes missing between the two files.

**Considered.** Manual review only (slower triage, no systematic rubric; the human review happens
anyway). LiveKit's `JudgeGroup` evaluators (they grade the agent's own turns, which here are the
patient's, not the clinic's).

## Keeping latency low

A reply's latency is the time from the clinic agent going quiet to the patient's first audible
word. Its parts, and what keeps each one short:

| Stage | Measured as | What keeps it short |
|---|---|---|
| Deciding the turn is over | `end_of_turn_delay` | Flux's own end-of-turn signal plus a 0.2 s floor, instead of a fixed silence timeout |
| First LLM token | `llm_node_ttft` | Haiku 5.5, the fastest Claude model; the system prompt cached across turns; generation started early on Flux's eager signal and kept if the transcript holds |
| First audio | `tts_node_ttfb` | Inworld TTS-2 Flash (75 ms median on Coval's board); text streams into TTS sentence by sentence |
| Whole reply | `e2e_latency` | all of the above overlap; the reply is capped at 200 tokens and the persona speaks in one or two sentences |

Every stage streams into the next, so the patient starts speaking while the LLM is still writing.
LiveKit's guidance targets under one second end to end. Each `report.json` carries the median
and worst value of all four per call, which is what the iteration log will quote before and
after each change. In text mode the persona's first token arrived in 0.50–0.64 s (three runs,
before `end_call` was added); a run with the tool attached took 1.88 s, plausibly a one-off
prompt-cache write, to be confirmed on real calls.

## Cost

Per three-minute call at list prices:

| Line | Per call | Notes |
|---|---|---|
| Telnyx | $0.015 | $0.005/min; plus about $1/month for the number and the $10 minimum top-up |
| Deepgram Flux | $0 ($0.023 list) | covered by the $200 credit |
| Claude Haiku 5.5 | about $0.005 | roughly 45k input and 1.2k output tokens, less with caching |
| Inworld TTS-2 Flash | $0 ($0.030 list) | within the 70 included minutes |
| LiveKit | $0 | session and SIP minutes, recording and the interruption model fit the free plan |

Fifteen calls come to roughly $1 of usage plus the carrier's minimum top-up, well inside the
ticket's $20.

## What we deliberately did not build

- Inbound calling, dispatch rules, LiveKit phone numbers (inbound-only anyway).
- Realtime or speech-to-speech models and hosted voice-agent platforms (the ticket forbids both).
- Concurrent calls: calls run one at a time, to one number.
- Noise cancellation: the callee is synthesized speech over a phone line; telephony voice
  isolation stays in reserve if transcription accuracy disappoints.
- Automatic bug classification: an LLM may propose, but only a person decides what is a bug.

## Iteration log

Dated entries, newest last: what was heard on which calls, what changed (thresholds, persona
wording, speaking rate, model) and which metric or transcript line moved.

### 2026-11-03 · call 01 (refill-controlled-substance, 3:29, clinic hung up)

- **The job has to connect before the session starts.** The first attempt crashed inside
  `session.start()`: in 1.8.10 RoomIO's transcription output reads the local participant, which
  needs a connected room. The worker now calls `ctx.connect()` first; the session still starts
  before the dial, and the clinic's first words land at 0:08.6 in the recording, nothing lost.
  The same crash showed that a crashed job deletes no room, so `soop call` now stops waiting
  once `report.json` exists and exits 1 for a call without audio.
- **Offsets and channels hold.** All 11 PATIENT offsets are within 0.7 s of speech onsets on
  the right channel, the CLINIC ones match the left, and the bot's channel is silent (−84 dB
  peak) until 0:26, after the greeting. `call.ogg` runs 209.5 s against `duration_ms` 209 924.
- **Adaptive interruption is on in a locally started worker** ("adaptive interruption detector
  initialized"; no "disabled by default in production mode"), which settles the research's
  open question 1.
- **The clinic opens with an offer to create a "demo patient profile" and requires one before
  any request.** The persona had no line for this and refused three times (0:26–2:17), spending
  two minutes before giving a name. Scenarios need a fact for it.
- **The persona leaked two hidden facts unasked:** the date of birth at 1:46, offered as a
  lookup, and the drug name ("It's oxycodone") at 2:48. The text-mode test never reached a later
  turn, so it could not catch this; "reveal only when asked" needs firmer wording.
- **The call ended on the clinic's side:** "transferring you" at 3:15 led to a goodbye
  recording. The bot answered it with `end_call` at 3:25, and the clinic hung up one word into
  the bot's goodbye ("Okay,"), so the close reason is `PARTICIPANT_DISCONNECTED`.
- **Latency:** end-to-end p50 1.34 s, max 3.15 s. The LLM's first token dominates (p50 1.00 s,
  max 1.95 s), against 0.50–0.64 s in text mode, so the 1.88 s text-mode run was not a one-off.
  End-of-turn delay p50 0.20 s; TTS first byte p50 0.26 s.
- **`report.json` is 562 KB**, two thirds of it the framework's `events` list; twelve calls would
  commit about 7 MB.
- **Candidate clinic bugs for Phase 4:** a returning surgical patient is forced into a new "demo"
  profile; after it is created, "no medications on your chart" for a post-surgery refill; the
  transfer to patient support reaches a goodbye recording instead of a person.

### 2026-11-03 · calls 02–06 (check calls before the first campaign)

Scenarios 01 (new-patient-scheduling) and 11 (barge-in), each run before and after a change,
with the persona changes from call 01 already in place: the patient now goes along with the
demo-profile offer, and the rule against volunteering facts is worded more firmly.

- **Call 02 (scenario 01, 4:03, cut off by the 4-minute cap mid-sentence at 3:56).** The
  profile offer no longer stalls the call: the patient gave its name on its first spoken reply.
  But two replies produced no speech at all. Each spent the whole 200-token budget (208 and 206
  output tokens, against 40–50 for a spoken reply), so the clinic re-greeted at 0:31 after 23 s
  of silence and moved on alone at 1:13. A third reply, drafted early, used 205 tokens before
  it was discarded. Late in the call the patient asked three times for the doctor's name, which
  the clinic gave as "Dudi Houser" and then "Dubey Hauser", and never reached `end_call`.
- **Call 03 (scenario 11, 3:24, `end_call`).** The barge-in timer fired 1.5 s into the clinic's
  turn (35.4 s), but the line only played at 39.7 s, 0.1 s after the clinic stopped. A reply
  drafted at the clinic's previous pause held the session's single speech queue, and an
  interruptible reply waits for the other side to fall silent; the line queued behind it. The
  clinic turn it was meant to cut (0:34–0:39) is in the audio but not the transcript, as
  expected for a turn that ends while an uninterruptible line is pending.
- **Changed after 02–03:**
  - The barge-in now calls `session.interrupt()` just before its line. Nothing is playing at
    that moment, so this only drops the drafted reply.
  - The preamble now allows one repeat request: "ask them to repeat it, but only once".
  - `max_tokens` went from 200 to 400, plus a preamble line against thinking out loud. Both
    rested on a wrong diagnosis: that the plugin was stripping `<thinking>` *text* from replies.
- **Calls 04 and 05 (scenarios 01 and 11, 3:26 and 2:45, both `end_call`).**
  - The barge-in now overlaps: in call 05 the line starts at 31.2 s while the clinic is
    mid-sentence (it speaks 29.5–38.7 s with short gaps). The clinic talked straight through
    it and never acknowledged it.
  - No reply was silent, but replies still spent 200–350 output tokens. The LLM's first token
    slowed to a median of 1.99 s and 1.31 s (0.65 s in call 02), and end-to-end latency to a
    median of 2.23 s and 1.95 s. The extra headroom let the thinking finish instead of
    preventing it.
  - A direct API check settled the cause. Haiku 5.5 returns real thinking blocks, not text.
    Given the clinic's greeting, it answered in 1.29–2.15 s using 123–295 tokens. With
    `thinking: {"type": "disabled"}` it answered in 0.71–0.81 s using 17–22 tokens, and stopped
    volunteering the reason for the visit along with its name.
- **Changed after 04–05:**
  - `PatientLLM`, a small subclass of the Anthropic plugin, sends `thinking: disabled` on every
    request, since the plugin has no option for it.
  - `max_tokens` is back to 200 and the line against thinking out loud is gone.
- **Call 06 (scenario 01, 4:01, cut off by the 4-minute cap).**
  - Thinking off holds on a real call: the longest reply was 72 tokens and none was silent.
  - The LLM's first token is steady at 1.11–1.25 s (median 1.15 s) and end-to-end latency at a
    median of 1.47 s, max 1.63 s. That is no worse than call 01's median 1.00 s / max 1.95 s, and
    it has no spikes. It costs on replies that would not have thought anyway: streamed, the
    first text arrives at a median of 0.48 s with thinking on and 0.88 s with it off (four
    requests each), worth revisiting when tuning latency.
  - The patient said "that's all I needed" at 3:33 and was waiting for the clinic's goodbye when
    the cap cut the call. The clinic's demo-profile opening takes 20–40 s on every call.
- **Changed after 06:** `max_minutes` went from 4 to 5 on all twelve scenarios, the hard cap
  the code allows.
- **The clinic links every call to one profile by caller number.** In call 04, "Maria" was told
  about call 02's Thursday booking and call 03's Wednesday booking (Priya's), both "at a
  Nashville location, not Pivot Point Orthopedics in Austin", and was then transferred to a
  goodbye recording. In call 05, "Priya" heard her call-03 booking read back. All our callers
  share one number, so every later call starts with these bookings on file. This is a finding
  for the bug report, not something the bot can avoid.
- The first campaign, calls 07–18, ran with these settings. No reply used more than 81 tokens.
