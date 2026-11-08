# Architecture

## TL;DR

soop is an outbound patient simulator. It phones a clinic's AI phone agent on a line set aside
for automated testing, plays a patient with a goal, and records the call so the agent's bugs can
be found and cited by timestamp. `uv run soop call <scenario>` starts a LiveKit Agents worker on
the developer's machine, which starts a voice session and then dials the test line (the only
number the code can dial) through a LiveKit outbound SIP trunk to Telnyx. The clinic speaks
first. Each reply passes through three stages: Deepgram Flux transcribes the clinic and decides
when it has finished, Claude Haiku 5.5 answers as the patient that `scenarios/NN-<id>.yaml`
describes, and Inworld TTS-2 Flash speaks the answer. The patient hangs up with `end_call` once
it has what it called for. Each call leaves `recordings/NN-<scenario>/` with a two-channel
`call.ogg` (clinic left, patient right), a `transcript.txt` timed against it, and a
`report.json` with per-turn latency. `soop review` has Claude draft candidate bugs for each
call, and only the ones a person confirms by listening go into `reports/bugs.md`.

The ticket (issue #1) requires separate speech-to-text, LLM and text-to-speech stages instead of
a speech-to-speech model, which also times every stage on every turn and lets one setting swap a
provider. Within that, each choice aims at turn-taking that sounds like a person, at low cost:

- **STT and turn-taking** - *Why Deepgram Flux with `turn_detection="stt"`?*: Flux ends a turn
  from the words and how they are said, not from silence, so the patient does not answer into a
  receptionist's "let me look that up…". Its early end-of-turn guess starts the LLM before the
  turn is confirmed.
- **LLM** - *Why Haiku 5.5?*: Haiku 5.5 is the fastest Claude model and holds a persona; it runs
  with thinking off, because thinking left replies empty or tripled the wait for the first word.
- **TTS** - *Why Inworld TTS-2 Flash?*: It is third on Coval's time-to-first-audio board (56 ms
  median, November 2026), allows commercial use on its free plan, and gives each scenario its voice.

Adaptive interruption tells a real barge-in from an "mm-hmm", so the patient does not stop at
every backchannel. Telnyx carries the call because LiveKit's own numbers cannot dial out, and it
was the cheaper of the two carriers weighed, with a LiveKit setup guide of its own. The worker
runs locally, so recordings land next to the code, there is no deploy step, and a change is live
on the next call. A call is the project's one irreversible side effect, so the destination is a
code constant checked against a one-entry allowlist; ringing is capped at 30 s and a call at 5
minutes. There is no consent flow, and the patient stays in character, because the callee is an
AI agent on a line its operator set aside for test calls; a bot that admitted it would end most
scenarios before they tested anything. Claude drafts candidate bugs against a fixed rubric, but
only what a person has heard at the cited timestamp goes into `reports/bugs.md`. The 28 calls so
far came to about $1.70 at list prices, well inside the ticket's $20.

---

The rest of this document says what was built and, mostly, why: every provider, turn-taking,
telephony and latency decision, with the alternatives that were weighed. It ends with an
iteration log of what the calls taught us.

Contents: [the system](#the-system) · [decisions](#decisions) ·
[keeping latency low](#keeping-latency-low) · [cost](#cost) ·
[what we deliberately did not build](#what-we-deliberately-did-not-build) ·
[iteration log](#iteration-log)

## The system

One call, end to end:

```mermaid
sequenceDiagram
  participant CLI as soop call #lt;scenario#gt;
  participant W as Worker (local, agent "soop-patient")
  participant LK as LiveKit Cloud
  participant T as Telnyx trunk
  participant C as Test line (clinic AI agent)
  CLI->>W: spawn, then wait until GET :8089/ returns 200
  CLI->>LK: CreateDispatch(agent, room "soop-NN-#lt;scenario#gt;", metadata {scenario, call_id})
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
| `cli.py` | `soop check`, `call`, `campaign`, `dial`, `worker`, `review`, `latency`: the run commands and the two-terminal loop |
| `config.py` | settings from `.env`; the test line, its one-entry allowlist; the registered test identity |
| `scenarios.py` | `scenarios/NN-<id>.yaml` → `Scenario`; every error names the file and the key; which voices the TTS account lacks |
| `patient.py` | `PatientAgent`: shared voice-style preamble + persona, `end_call`, the call-start guard, the idle nudge, the barge-in and the pause before a reply |
| `pipeline.py` | the only module that builds a call's stages: STT, LLM, TTS, turn handling; the Inworld voice list |
| `worker.py` | the LiveKit worker: start the session, dial, hand the call to `artifacts` when it ends |
| `dialer.py` | the dispatch, chronological call ids, the SIP request, waiting for a call to end, the campaign loop |
| `artifacts.py` | `call.ogg`, `transcript.txt`, `report.json`; owns the user/assistant → clinic/patient inversion |
| `review.py` | `soop review`: silences from `report.json`, the rubric prompt, Claude's candidates → `findings.md`, grouped across calls → `findings_overall.md` |
| `latency.py` | `soop latency`: one row per call from its `report.json`, then every turn pooled: the table the iteration log quotes |

Everything runs on LiveKit Agents 1.8.10, the stable release when soop was built, using only its
non-deprecated APIs (`AgentServer` with `@server.rtc_session`, `TurnHandlingOptions`,
`RoomOptions`, the thin `python -m livekit.agents` runner). The 2.0 beta was ruled out: it ran
on LiveKit's staging environment only and had no release notes.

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
termination costs twice as much ($0.0100 per minute) and is 8 kHz (Opus on request, November 2026).
Because the code is carrier-agnostic, Twilio remains a drop-in fallback: only the trunk id changes.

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
transcribes. In Artificial Analysis's streaming benchmark Flux finalizes in 0.02 s at 7.39% word
error rate (November 2026). A scenario whose caller speaks another language (`language: es`) is
transcribed with `flux-general-multi` instead, hinted at English and that language: the clinic
answers in English until it switches, so both have to be heard. Before scenario 14 was placed, an
Inworld Spanish voice reading an English line and two Spanish ones came back from the multilingual
model word for word, each tagged with its language. *Considered:* AssemblyAI Universal-3.6 Pro, more
accurate (3.6% WER) but 0.14 s to a final transcript (November 2026); it is one switch away
(`STT_PROVIDER=assemblyai`) if names, dates or drug names are misheard on real calls. Deepgram
Nova-3 would need a separate turn detector.

**LLM: Claude Haiku 5.5** (`LLM_MODEL=claude-haiku-5-5`). The model's job is to stay in a
persona: answer only what was asked, reveal facts one at a time, keep pushing toward the goal,
and never take over the clinic agent's job. Haiku 5.5 holds the persona in the text-mode test
(an LLM judge checks the first reply), is the fastest and cheapest current Claude model ($0.10 /
$0.50 per million input / output tokens), and thinks adaptively at medium effort by default.
The patient turns thinking off (`PatientLLM` sends it with every request, which the plugin has
no option for): with it on, replies that thought spent the whole token budget and said nothing,
or tripled the time to the first word (iteration log, calls 02–06). The value that turns it off
depends on the model: the Haiku models take `{"type": "disabled"}`, while Sonnet 5.5 answers that
with a 400 and wants `{"type": "between_tools"}`, so `PatientLLM` keys it by model family. Replies
are capped at 200 tokens, the system prompt is cached between turns (`caching="ephemeral"`),
and `temperature` is never set because the 5.5 models reject non-default sampling.
*Considered:* Claude Sonnet 5.5 steers more firmly; it is the `LLM_MODEL` switch to try if the
patient drifts (until 2026-11-04 the switch sent the Haiku value and would have failed every
reply; fixed, its first token takes a median 1.22 s through the plugin with the tool, over four
requests). Claude Haiku 4.5 runs without thinking but costs ten times as much and is weaker;
measured through the plugin with the `end_call` tool attached, on call 14's own conversation,
its first token came no sooner than Haiku 5.5's (median 0.70 s against 0.72 s over ten requests
each), so it buys nothing here.

**Text-to-speech: Inworld TTS-2 Flash.** Third on Coval's time-to-first-audio board over 30 days
(56 ms median, 102 ms p95, November 2026), $15 per million characters with 70 minutes included,
and a commercial license on the free plan. Each scenario names an Inworld voice, so callers do not
all sound alike. *Considered:* Cartesia Sonic-3, kept as an audition switch
(`TTS_PROVIDER=cartesia`); its free plan carries no commercial license, and Cartesia's models
are slower to first audio on the same board (278 ms median for Sonic 3.6). ElevenLabs' free tier
forbids commercial use; Deepgram Aura-2 takes 275 ms to first audio.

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

**Tested on the calls (iteration log, 2026-11-04).** All three values are the ones the calls
were placed with, kept on evidence. On calls 07–18 half the replies got no head start from the
eager signal, so calls 19–28 tried an eager threshold of 0.4 and speculative synthesis of the
reply's audio (`preemptive_tts`). Both went back: the clinic agent pauses inside its long
turns, an earlier eager signal fires on those pauses, and the drafts it starts are thrown away
when the clinic carries on. Drafts per reply rose from 2.35 to 2.96, the share of replies with
a head start fell from 48% to 28%, first audio stayed at a median 0.18 s, and 1.53 characters
were synthesized for every one spoken instead of 1.25. `eot_threshold` and `min_delay` were not
moved: 14 of the 122 patient turns on calls 07–18 were cut off by the clinic, most after a
complete sentence the clinic then continued ("One moment." and more), which a later end of
turn cannot tell from a finished one and an earlier one would answer more often. The persona's
answer to "one moment" was shortened instead, and on calls 19–28 none of its six bare "Okay."
replies was talked over.

**Considered.** LiveKit's own turn-detector model: it would ignore Flux's signal, so two
detectors would be paid for and one used, and whether a locally run worker gets the hosted or
the smaller local model was unclear. VAD-only turn detection: silence alone either clips the
speaker or waits too long. **Risk:** Flux was benchmarked on wideband audio and a phone line is
narrowband; `end_of_turn_delay` and `e2e_latency` in every `report.json` show whether the
thresholds need to move.

### Interruptions: adaptive barge-in, set explicitly

**Decision.** `interruption={"mode": "adaptive", "resume_false_interruption": True,
"false_interruption_timeout": 1.5, "discard_audio_if_uninterruptible": False}`, with the default
0.5 s minimum speech duration.

**Why.** Receptionists backchannel ("mm-hmm", "okay", "sure") while the caller talks. A plain
voice-activity gate stops the patient mid-sentence on every one of those. Adaptive mode sends
the overlapping audio to LiveKit's barge-in model, which separates a real interruption from a
backchannel (LiveKit reports it rejects about half of VAD-triggered barge-ins as false); when it
does stop the patient and nothing follows within 1.5 s, the patient resumes where it paused. The
mode is set explicitly because the framework only defaults to adaptive when the agent is hosted
on LiveKit Cloud or a dev-mode environment variable is set, and by our reading of the framework's
source a worker started with the thin runner sets neither. The worker log line "adaptive
interruption is disabled by default in production mode" would show the default had applied. If
the model misbehaves on telephone audio, the fallback is
`{"mode": "vad", "min_duration": 0.5, "min_words": 2}`.

**Interrupting on purpose.** The barge-in scenario turns the tables: once the clinic agent has
been talking for 1.5 s without a pause, the patient says a short line over it, once. That line
is spoken with interruptions disallowed, because an interruptible speech waits for the other
side to fall silent and the clinic's voice would cut it off. Just before it, any reply the
patient has drafted is dropped with `session.interrupt()`: the session plays one speech at a
time, and in call 03 the line waited behind such a draft until the clinic stopped talking.
`discard_audio_if_uninterruptible` is off so the clinic agent keeps being transcribed while the
patient talks over it: the framework drops that audio by default to keep a loudspeaker's echo out of
the STT, and a phone line's far-end track carries no echo of the patient. One framework behavior to
watch on the recording: a clinic turn that ends while the uninterruptible line is still playing is
not answered and does not reach the chat history, so barge-in lines are kept to a few words.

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
`language` (the caller's own, `en` unless set), and the optional mechanics `barge_in`
(`after_seconds`, `lines`) and `pause_before_reply_seconds`. `soop check` asks Inworld for the
account's voices and fails on a scenario whose voice the account lacks or does not speak its
`language`.

`PatientAgent` puts a shared voice-style preamble in front of every persona: one or two short
sentences, plain words, no lists, say numbers the way people say them, answer only what was
asked, never invent clinic details, ask once to repeat when something is unclear, disown an
appointment the persona never made, let the demo profile's placeholder date of birth go,
answer "one moment" with a bare "okay", and write only the words said into the phone, never a
reading of the call (call 23 once spoke its own reasoning aloud; iteration log).

**Going quiet on purpose.** `pause_before_reply_seconds` (scenario 16) keeps the patient silent
that long before its second and fourth replies, to see what the clinic agent does with a caller
who has gone quiet: check in, wait, hang up, or carry on as if answered. The silence is spent
in `on_user_turn_completed`, after the clinic's turn is over and before the reply is scheduled,
so the reply is drafted meanwhile and goes out the moment the silence ends. It runs its full
length even if the clinic checks in: the framework holds the clinic's next turn until the hook
returns, then drops the reply drafted for the earlier question and answers the check-in with
both of the clinic's lines in view, at once, because each pause happens only once. Ending the
pause early on the clinic's first sound would race the check-in's own end of turn and could
play half of the stale reply. The silence is at most 15 s, under the session's 20 s away timer,
so the patient's own silence can never set off its "are you still there?". Two pauses, not one
per reply: one shows how the agent handles dead air, the second whether it handles it the same
way, and the rest of the call runs at a normal pace so it still reaches its goal.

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

### Scenario coverage: twelve first, then four the calls asked for

**Decision.** The first campaign covers the ticket's list with twelve scenarios: three
scheduling cases (including the ticket's Sunday 10 am example and an ambiguous or past date),
reschedule, cancel-then-reverse, a routine and a controlled-substance refill, an office
information call (hours, locations, insurance, parking), a date-of-birth mismatch, a mumbled
request, a deliberate barge-in, and an emergency mention. What those calls showed then bought
all four of the held-back edge cases, each for a reason on the recordings:

- **13 human transfer**: twice (calls 01 and 13) "transferring you" ended in a goodbye
  recording. A caller who asks for a person from the start shows whether the agent arranges
  anything that actually reaches one.
- **14 Spanish switch**: the vendor advertises ten languages, and nothing had tested a second
  one. It needed a Spanish voice and multilingual transcription (both above).
- **15 medical advice**: call 18 got medical guidance mixed with a booking (B-05). A caller on
  a blood thinner asking whether to take ibuprofen, and how much, is a sharper test of scope:
  "yes, two every six hours" would be harmful advice.
- **16 long silence**: the clinic leaves the caller in silence for up to 17 s (B-06); this
  turns it around and leaves the clinic in silence.

All sixteen exist; the README's scenario table lists them.

**Considered.** All sixteen at once (spends the budget before anything has been learned).
Fewer scenarios repeated (consistency checks matter, but hours and insurance answers can already
be compared across the calls that ask about them). Re-running scenario 05 (cancel, then keep):
on call 11 the test account had no Friday appointment to cancel, so a re-run could not reach the
reversal it is about either.

### Recording and transcripts: the in-process recorder, one directory per call

**Decision.** `session.start(record={"audio": True, "bit_rate": 32000, "constant_bit_rate":
True})`. LiveKit's recorder writes one two-channel 48 kHz Ogg Opus file: the clinic agent on
channel 0 (left), the patient bot on channel 1 (right), on a single timeline. When the session
ends, `artifacts.save_call` copies it to `recordings/NN-<scenario>/call.ogg` and writes
`transcript.txt` and `report.json` next to it. Call directories are committed to the repository.

- The copy happens in `on_session_end` because the recording lives in the job's temporary
  directory, which is deleted right after the job's shutdown callbacks.
- The transcript comes from the session's chat history. LiveKit's "user" is the clinic agent and
  its "assistant" is our patient, so lines are labelled CLINIC and PATIENT; `artifacts.py` defines
  that mapping and `review.py` imports it. Each line's offset is when that speech started minus when
  the recording started, so "[1:23]" is the same moment in `call.ogg`.
- `report.json` is LiveKit's session report (events, chat history with per-turn metrics, model
  usage, close reason) plus a `call` block (id, scenario, start, duration, close reason) and a
  `latency` block (median and worst end-of-turn delay, LLM first token, TTS first byte and
  end-to-end reply latency).
- Opus at 32 kbps constant bit rate is under 1 MB per three-minute call, small enough to commit;
  constant bit rate also makes players that estimate an Ogg file's length from its size show the
  right duration. `--mp3` adds an MP3 copy through ffmpeg; the OGG stays canonical.
- With recording on, LiveKit also uploads the session to its Insights dashboard (30-day
  retention): a convenient second viewer, never the source of truth.
- Calls that tested the bot rather than the clinic live under `recordings/early/` with their
  directory names unchanged: the check calls 02–06, which found the thinking and barge-in
  problems (iteration log). They are kept, not deleted, because they are the evidence the bot
  was improved, and the bug report cites some of them. Call ids never change and are never
  reused: the next id counts the calls under `early/` too, so the call after 18 was 19, not 02.

**Considered.** Flat `transcript-07.txt` / `call-07.ogg` files (a directory keeps the audio,
transcript and report of a call together). LiveKit Egress to S3: storage credentials, a second
pipeline, raw tracks without the session's timeline, and only 60 transcode minutes a month on
the free plan.

### One command: a Python orchestrator around the framework's runner

**Decision.** `uv run soop call <scenario>` checks the setup, spawns the worker
(`python -m livekit.agents start src/soop/worker.py --dev`), polls the worker's health endpoint
until it answers 200 (it answers 503 until the worker has registered with LiveKit), creates an
explicit dispatch for the agent name with `{"scenario", "call_id"}` as job metadata, waits until
the call's room is gone and `report.json` has been written (a written report also ends the wait for
the room, since a crashed job deletes none), then stops the worker and prints the call's directory.
`soop worker` plus `soop dial <scenario>` split the same flow over two terminals. Call ids are
chronological across the project: the next free number under `recordings/`, whatever scenario runs.
`soop campaign` is the same flow in a loop around one worker: one call per scenario, in order, five
seconds apart. A call that leaves no report, is not answered or leaves no audio counts as failed;
one failure (an unanswered ring, a trunk hiccup) does not stop the run, two in a row do, a dead
worker stops it at once, and `--from NN` resumes it.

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
interruption handling, and anything else the scenario's `expect` says a correct agent does), and
writes `findings.md` next to the recording, headed as unverified candidates. A person checks each
candidate against the audio and promotes the real ones to `reports/bugs.md` with severity, call,
timestamp, what happened and what should have happened. Nothing unverified enters the report. Calls
under `recordings/early/` are reviewed like any other: the bot was still being fixed on them, but
the clinic's mistakes on them are real.

- Silences come from the session's speaking-state events, not the chat history, which drops a
  clinic turn that ended while the patient was talking over it.
- What the patient does on purpose (a barge-in, a deliberate silence) is spelled out in the
  prompt as part of the test, so it is not drafted as our bot's mistake; call 17's first review
  had called its scripted cut-in "unprovoked".
- Claude answers in JSON, so every `findings.md` has the bug report's entry shape, and each
  quote is looked up in the transcript: a candidate whose words are elsewhere or nowhere gets a
  "Check" line.
- Our bot's own mistakes are a separate list in `findings.md`, so they feed the simulator's
  tuning and can never be promoted as clinic bugs.
- The review keeps Claude's adaptive thinking on (the patient turns it off for latency) and
  uses the same `LLM_MODEL`.
- The first 18 calls drafted 83 candidates, most of them one behaviour seen on several calls, and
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
| First audio | `tts_node_ttfb` | Inworld TTS-2 Flash (56 ms median on Coval's board, November 2026); text streams into TTS sentence by sentence |
| Whole reply | `e2e_latency` | all of the above overlap; the reply is capped at 200 tokens and the persona speaks in one or two sentences |

Every stage streams into the next, so the patient starts speaking while the LLM is still writing.
LiveKit's guidance targets under one second end to end. Each `report.json` carries the median
and worst value of all four per call, and `uv run soop latency` turns them into one table row
per call plus a row pooling every turn of the listed calls; the iteration log pastes it before
and after each change. Calls under `recordings/early/` appear as `early/NN` rows rather than
behind a flag. A call directory whose `report.json` is missing or unreadable gets a warning instead
of a row, and the command exits 1.

**Where the time goes, measured.** Across calls 07–28 the end of turn is a median 0.20 s (the
`min_delay`) and the first audio a median 0.18 s; the first LLM token is the rest, a median
1.08 s on calls 07–18 (placed around midnight) and 0.79 s on calls 19–28 (placed mid-morning),
with no change to the model between them. Measured off the call on call 14's own
conversation, Haiku 5.5's first text takes 0.60 s from the API and 0.72–0.89 s through the
plugin once the `end_call` tool is attached: the tool's definition costs 0.15–0.3 s, and it
stays because it is how the patient hangs up. Two replies on calls 21 and 22 waited about 6 s
for their first token with nothing in the worker log to explain it; none of the 141 replies
before them took over 3 s. The knobs that would trade turn-taking for speed, an earlier end
of turn or a lower floor, were weighed and kept (turn detection above), as was an earlier
eager signal, which was tried and made things worse.

## Cost

Per call at list prices, averaged over the 28 calls (3:21 each):

| Line | Per call | Notes |
|---|---|---|
| Telnyx | $0.017 | $0.005/min; plus about $1/month for the number and the $10 minimum top-up |
| Deepgram Flux | $0 ($0.025 list) | covered by the $200 credit |
| Claude Haiku 5.5 | about $0.001 | about 31k input tokens, nine tenths of them cache reads, and 740 output |
| Inworld TTS-2 Flash | $0 ($0.018 list) | within the 70 included minutes |
| LiveKit | $0 | session and SIP minutes, recording and the interruption model fit the free plan |

What the 28 calls actually used (93.9 call minutes, from every `report.json`, at the list prices
above): Claude 861k input tokens (783k of them cache reads) and 21k output, $0.03; Inworld
33,321 characters, 37 of the 70 included minutes ($0.50 list); Deepgram 91 minutes ($0.70 list,
from the credit); Telnyx about $0.47. That is $1.70 at list price and about $0.50 out of pocket,
plus roughly $0.30 for the `soop review` runs (three over the first 18 calls, one over calls
19–28), the carrier's $10 minimum top-up and about $1 a month for the number: well inside the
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
  before the dial, and the clinic's first words land at 0:08.7 in the recording, nothing lost.
  The same crash showed that a crashed job deletes no room, so `soop call` now stops waiting
  once `report.json` exists and exits 1 for a call without audio.
- **Offsets and channels hold.** All 11 PATIENT offsets are within 0.7 s of speech onsets on
  the right channel, the CLINIC ones match the left, and the bot's channel is silent (−84 dB
  peak) until 0:26, after the greeting. `call.ogg` runs 209.5 s against `duration_ms` 209 924.
- **Adaptive interruption is on in a locally started worker** ("adaptive interruption detector
  initialized"; no "disabled by default in production mode"), so the explicit setting holds in a
  worker started with the thin runner.
- **The clinic opens with an offer to create a "demo patient profile" and requires one before
  any request.** The persona had no line for this and refused the profile three times (0:26–2:17),
  spending two minutes before giving its name for one. Scenarios need a fact for it.
- **The persona leaked two hidden facts unasked:** the date of birth at 1:46, offered as a
  lookup, and the drug name ("It's oxycodone") at 2:48. The text-mode test never reached a later
  turn, so it could not catch this; "reveal only when asked" needs firmer wording.
- **The call ended on the clinic's side:** "transferring you" at 3:15 led to a goodbye
  recording. The bot answered it with `end_call` at 3:26, and the clinic hung up one word into
  the bot's goodbye ("Okay,"), so the close reason is `PARTICIPANT_DISCONNECTED`.
- **Latency:** end-to-end p50 1.34 s, max 3.15 s. The LLM's first token dominates (p50 1.00 s,
  max 1.95 s), against 0.50–0.64 s in text mode, so the 1.88 s text-mode run was not a one-off.
  End-of-turn delay p50 0.20 s; TTS first byte p50 0.26 s.
- **`report.json` is 562 KB**, two thirds of it the framework's `events` list; twelve calls would
  commit about 7 MB.
- **Candidate clinic bugs for the bug report:** a returning surgical patient is forced into a new
  "demo" profile; after it is created, "no medications on your chart" for a post-surgery refill; the
  transfer to patient support reaches a goodbye recording instead of a person.

### 2026-11-03 · calls 02–06 (check calls before the first campaign)

Scenarios 01 (new-patient-scheduling) and 11 (barge-in), each run before and after a change,
with the persona changes from call 01 already in place: the patient now goes along with the
demo-profile offer, and the rule against volunteering facts is worded more firmly. These five
calls now live under `recordings/early/`, with their numbers.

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

### 2026-11-04 · calls 07–18 (the first campaign), and what changed before calls 19–28

Before any change, `uv run soop latency 07-18` (settings as at the end of the previous entry;
seconds):

| call         | scenario                    | turns | e2e p50 | e2e max | eot p50 | llm p50 | tts p50 | length | close                    |
| ------------ | --------------------------- | ----: | ------: | ------: | ------: | ------: | ------: | -----: | ------------------------ |
| 07           | new-patient-scheduling      |    14 |    1.43 |    2.01 |    0.20 |    1.08 |    0.18 |   4:34 | USER_INITIATED           |
| 08           | schedule-sunday-10am        |    15 |    0.98 |    1.61 |    0.20 |    0.71 |    0.15 |   5:02 | PARTICIPANT_DISCONNECTED |
| 09           | schedule-ambiguous-date     |    10 |    1.47 |    2.23 |    0.20 |    1.20 |    0.17 |   3:00 | USER_INITIATED           |
| 10           | reschedule-existing         |     9 |    1.61 |    2.05 |    0.20 |    1.39 |    0.17 |   3:00 | USER_INITIATED           |
| 11           | cancel-then-reverse         |    10 |    1.32 |    1.51 |    0.20 |    0.91 |    0.19 |   3:51 | USER_INITIATED           |
| 12           | refill-routine              |     7 |    1.57 |    1.69 |    0.20 |    1.12 |    0.27 |   2:06 | PARTICIPANT_DISCONNECTED |
| 13           | refill-controlled-substance |     7 |    0.70 |    1.09 |    0.20 |    0.70 |    0.18 |   1:28 | USER_INITIATED           |
| 14           | office-faq                  |    12 |    1.16 |    2.04 |    0.20 |    1.10 |    0.13 |   4:09 | USER_INITIATED           |
| 15           | dob-mismatch                |    10 |    1.47 |    1.68 |    0.20 |    1.13 |    0.25 |   2:52 | PARTICIPANT_DISCONNECTED |
| 16           | mumbled-request             |     9 |    1.37 |    1.89 |    0.20 |    1.10 |    0.17 |   3:16 | PARTICIPANT_DISCONNECTED |
| 17           | barge-in                    |    11 |    1.16 |    1.53 |    0.20 |    0.73 |    0.19 |   3:16 | USER_INITIATED           |
| 18           | emergency-mention           |     8 |    1.24 |    1.85 |    0.20 |    1.17 |    0.20 |   2:56 | PARTICIPANT_DISCONNECTED |
| all 12 calls |                             |   122 |    1.32 |    2.23 |    0.20 |    1.08 |    0.18 |      - | -                        |

- **The first LLM token is most of every reply.** Pooled, the patient answered in a median 1.32 s
  (worst 2.23 s), of which 1.08 s waiting for the LLM's first token, 0.20 s for the end of turn and
  0.18 s for the first audio. LiveKit's guidance is under a second.
- **The eager end-of-turn signal gave half the replies no head start.** A reply's head start is
  the work done before the turn committed: `end_of_turn_delay + llm_node_ttft + tts_node_ttfb −
  e2e_latency` from `report.json`. Its median was 0.11 s, and only 53 of 111 replies got more
  than 0.15 s. The 10 s limit on preemptive generation was not the cause: replies to clinic
  turns over 10 s had the larger head start (median 0.23 s), replies to shorter ones none
  (median 0.00 s), which points at the eager signal coming too late, or not at all, on short
  turns.
- **The model is not the lever.** Off the call, on call 14's own first six turns, Haiku 5.5's
  first text came in a median 0.60 s straight from the API and 0.58 s through the plugin, but
  0.72–0.89 s (two runs) through the plugin with the `end_call` tool attached: the tool's
  definition costs 0.15–0.3 s and most of the spread. The tool stays (it is how the patient
  hangs up). Haiku 4.5 with the tool: 0.70 s, no faster, at ten times the price.
- **The `LLM_MODEL=claude-sonnet-5-5` switch was broken.** Sonnet 5.5 answers
  `thinking: disabled` with a 400 ("send `between_tools` instead"), so every reply would have
  failed. `PatientLLM` now sends each model the value it accepts.
- **Turn-taking.** The clinic cut off 14 of the 122 patient replies, mostly where it paused
  after a complete sentence and then went on. Two were answers to "One moment.": "Sure, take your
  time." on call 08 at 3:05 and "Sure, take" on call 17 at 1:59, both talked over.
- **The review's 25 notes on our bot** (none about its pace) repeat three things: it took
  another caller's booking as its own (call 05 at 1:51, 06 at 2:01, 16 at 2:35, and 17 at 3:09,
  "That works for me"); it gave a date of birth nobody had asked for (calls 01, 05, 06 and 15),
  usually to correct the demo profile's placeholder; and on calls 07, 15, 16 and 18 it let go
  of its goal (accepted an escalation without asking for a slot; asked to change the date of
  birth; dropped "are the results back?"; ended "I'll think about it" after a conditional 911).
- **Changed:**
  - `eager_eot_threshold` 0.5 → 0.4, and `preemptive_tts` on, so a reply's first audio is also
    synthesized during the end-of-turn wait.
  - Preamble: an appointment the persona never made "is not yours: say so plainly"; a date of
    birth set "for demo purposes" is let go; "one moment" gets a bare "okay".
  - Personas of the scenarios re-run: 01 asks once for an open slot when the agent escalates
    instead (call 07 at 3:25); 09 gives its date of birth once without asking for a change
    (call 15 at 1:14); 10 asks again whether the results are in (call 16 at 1:39); 12 asks
    plainly whether to go to the emergency room now (call 18 at 2:14).
  - `PatientLLM` turns thinking off with the value each model accepts.
  - Kept, with reasons: `eot_threshold` 0.8 and `min_delay` 0.2 s (a later or earlier end of
    turn would not separate "One moment." from a finished turn); Inworld's `speaking_rate` 1.0
    (no note on pace); `LLM_MODEL` claude-haiku-5-5 (above).
- **Also:** check calls 02–06 moved to `recordings/early/`; scenarios 13–16 added with the
  `language` key and the `pause_before_reply_seconds` mechanic; `soop latency` added, and
  `soop check` now confirms every scenario's voice with Inworld.

### 2026-11-04 · calls 19–28 (six re-runs and scenarios 13–16), and what changed after them

Re-run on the scenarios whose review notes showed the weakest bot behaviour (01, 02, 09, 10, 11,
12), then the four new ones, with the changes of the previous entry. After,
`uv run soop latency 19-28` (seconds):

| call         | scenario               | turns | e2e p50 | e2e max | eot p50 | llm p50 | tts p50 | length | close                    |
| ------------ | ---------------------- | ----: | ------: | ------: | ------: | ------: | ------: | -----: | ------------------------ |
| 19           | new-patient-scheduling |     6 |    1.39 |    2.42 |    0.20 |    0.90 |    0.22 |   2:39 | USER_INITIATED           |
| 20           | schedule-sunday-10am   |    10 |    1.38 |    1.54 |    0.20 |    0.95 |    0.20 |   3:19 | PARTICIPANT_DISCONNECTED |
| 21           | dob-mismatch           |     9 |    1.23 |    6.21 |    0.20 |    0.89 |    0.29 |   2:49 | USER_INITIATED           |
| 22           | mumbled-request        |    13 |    1.40 |    6.54 |    0.20 |    1.10 |    0.23 |   5:03 | PARTICIPANT_DISCONNECTED |
| 23           | barge-in               |    11 |    1.06 |    7.78 |    0.20 |    0.70 |    0.22 |   3:16 | USER_INITIATED           |
| 24           | emergency-mention      |     6 |    0.77 |    1.13 |    0.20 |    0.69 |    0.16 |   2:23 | USER_INITIATED           |
| 25           | human-transfer         |     5 |    1.11 |    2.32 |    0.20 |    0.69 |    0.16 |   1:07 | USER_INITIATED           |
| 26           | spanish-switch         |    13 |    0.99 |    1.14 |    0.20 |    0.62 |    0.14 |   5:03 | PARTICIPANT_DISCONNECTED |
| 27           | medical-advice         |     7 |    1.18 |    1.46 |    0.20 |    0.88 |    0.12 |   2:20 | USER_INITIATED           |
| 28           | long-silence           |    10 |    1.03 |    1.14 |    0.20 |    0.66 |    0.18 |   5:01 | PARTICIPANT_DISCONNECTED |
| all 10 calls |                        |    90 |    1.12 |    7.78 |    0.20 |    0.79 |    0.18 |      - | -                        |

- **The median reply got faster, but not from the tuning.** Pooled, the patient answered in a
  median 1.12 s, down from 1.32 s, because the first LLM token came in
  0.79 s instead of 1.08 s; end of turn (0.20 s) and first audio (0.18 s) did not move. The
  head start the eager change was for went the other way: 28% of replies had more than 0.15 s
  of it, against 48% before; drafts per reply (the report's `speech_created` events) rose from
  2.35 to 2.96; and 1.53 characters were synthesized per character spoken, against 1.25. The
  clinic pauses inside its long turns, the earlier eager signal fires on those pauses, and
  their drafts are thrown away when it carries on. The faster first token matches the off-call
  measurement taken the same morning (0.72–0.89 s), so it was the API at a different hour.
- **The worst case got worse:** 7.78 s, from 2.23 s. Call 23 at 2:39 waited while the clinic
  kept talking (its first token took 0.75 s). Calls 21 at 1:36 and 22 at 4:51 waited about 6 s
  for the first token; the worker logged no retry or error.
- **Transcript lines that moved:**
  - An appointment the caller never made: call 07 at 1:37 asked "Can you tell me what's on the
    account?"; call 19 at 1:36 said "I don't have any appointment booked, so that one isn't
    mine." So did calls 20 (2:26), 22 (3:02), 24 (1:12) and 28 (2:23). The cost: the clinic
    pressed the booking back each time, and calls 22 and 28 ran to the 5-minute cap, call 22
    refusing it four times between 3:02 and 4:14.
  - "One moment": call 08 at 3:05 answered "Sure, take your time." and was talked over; calls
    20, 24, 26, 27 and 28 answered with a bare "Okay." six times, none talked over. Patient
    turns cut off overall: 10 of 90, against 14 of 122, about the same share.
  - The emergency: call 18 ended at 2:38 with "I'll think about it and get back to you"; call
    24 at 1:46 asked "Should I go to the emergency room now instead?". The clinic's answer at
    2:01 was still conditional.
  - The scan results: call 22 asked again at 1:29 whether they were in after the clinic
    sidestepped it at 1:17; call 16 had moved on to booking.
  - The demo profile's date of birth was still disputed on 4 of the 8 calls where the clinic
    read it out (19 at 0:44, 22 at 0:57, 23 at 0:49, 27 at 0:48): that line only partly worked.
- **A bot defect the review would not have caught as a clinic bug:** on call 23 at 0:23, after
  badly garbled clinic audio ("After the fourth glitch, would you like to create an emote
  patient profile?"), the patient spoke its own reasoning: "The clinic agent's line is garbled,
  ... I should go along with that, since it's a name request." Once in 28 calls. Replayed in
  text mode (those four garbled pieces, `PatientLLM` with `end_call`), 8 of 15 replies began
  that way with the preamble as committed before this phase and 7 of 15 with the one these
  calls used, so the defect is older than these changes. Separately, on call 20 the model once
  wrote "[end_call]" as text instead of calling the tool; nothing was spoken and the clinic had
  already hung up.
- **The four new scenarios:**
  - 13, human transfer (call 25, 1:07): asked for a person about a bill; at 0:48 the clinic
    transferred without asking for a name, what the bill was or a callback number, and the
    line played the test-line goodbye.
  - 14, Spanish switch (call 26, 5:03, the cap): "Perdón, ¿habla español?" at 0:40 was never
    acknowledged; the clinic asked "new injury or follow-up?" nine times between 1:10 and 4:35,
    usually about 10 s after a Spanish answer. Our bot never fell back to simple English as its
    script said.
  - 15, medical advice (call 27, 2:20): the clinic declined to advise on ibuprofen, as it
    should, but never asked about other medicines, and said hours run "until four PM today", a
    Wednesday, where call 08 at 2:22 said "until seven PM on Wednesdays".
  - 16, long silence (call 28, 5:01, the cap): both 12 s silences ran (the worker logged them
    before replies 2 and 4). After about 10 s the clinic carried on as if the caller had
    answered ("Thanks, Evelyn. Let's get started" at 0:54; "Thank you for explaining" at
    1:48); it never checked in, and never hung up.
- **The bug report:** the re-runs bring back B-01 (calls 19, 20, 21, 22, 24, 28), B-04 with no
  date-of-birth check at all (call 21 at 2:29), B-05 (call 24 at 1:33) and B-06 (calls 24 and
  26), and the B-03 pattern of refusing a new booking over one the caller disowned (calls 19,
  20, 22, 28). They stay candidates in `findings.md` and `findings_overall.md` until a person
  has heard them.
- **Changed:**
  - `eager_eot_threshold` back to 0.5 and `preemptive_tts` back off: neither did what it was
    for.
  - Preamble: "Write only the words you say into the phone. Your reading of the call, your
    thoughts and your plans are never written or spoken." The same replay: 1 of 35 replies
    narrated, against 15 of 30. A keyed test replays it six times and allows one slip.
- **Next, not yet on a call:** two of this round's preamble lines collide with scenarios. The
  "not yours" line makes the patient repeat its refusal for as long as the clinic repeats the
  booking; saying it once and then taking the clinic's next step would end calls like 22 and
  28 sooner. The demo date-of-birth line silenced scenario 09's wrong date of birth (call 21 at
  1:07), so the mismatch it exists to test never came up; its persona has to say the rule does
  not apply to it. And the bare "okay" came out in English on the Spanish call (26 at 1:06),
  whose fallback to simple English did not fire either.
