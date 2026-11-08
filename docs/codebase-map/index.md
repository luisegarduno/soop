---
title: Codebase map
hide:
  - navigation
  - toc
---

# Codebase map

<div class="soop-map" data-src="soop-map.json" data-layout="soop-map.layout.json" data-repo="https://github.com/luisegarduno/soop/blob/main/" data-mobile-focus="Live call">
<link rel="stylesheet" href="map.css">
<noscript>
<!-- map-fallback:start -->
<p>This page is an interactive map of soop and needs JavaScript. The same parts as a list:</p>
<h2>Entry points</h2>
<ul>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L253">soop call</a> (uv run soop call &lt;scenario&gt;): One call end to end: checks setup, spawns the worker, dispatches, waits for the room to close and report.json, prints the summary.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L369">soop campaign</a> (--only 02,11 · --from 05): Every selected scenario in order through one worker, one call at a time; prints a table and how to resume.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L241">soop worker + dial</a> (two-terminal loop): Runs the worker in the foreground in one terminal and places single calls through it from another.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L149">soop check</a> (keys · allowlist · scenarios · voices): Preflight run before every call: env vars, the one-number dial allowlist, all scenario YAMLs and their Inworld voices.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L448">soop review</a> (&lt;calls&gt; | --all | --overall): Has Claude draft candidate clinic bugs per call, then group them across calls. Needs only ANTHROPIC_API_KEY.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L563">soop latency</a> (one row per call + pooled): Reads report.json files only and prints e2e, end-of-turn, LLM first token and TTS first byte per call.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/tests/test_persona.py#L47">Persona test</a> (pytest · skipped without keys): Runs the patient in text mode against the clinic greeting and has an LLM judge grade the first reply. Skips itself without API keys, as in CI.</li>
<li>Human verification (listens at the cited timestamp): A person plays call.ogg at each candidate's moment; only what they hear is promoted to the bug report.</li>
</ul>
<h2>Agents</h2>
<ul>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/patient.py#L109">Patient agent</a> (PatientAgent · persona + end_call): Plays the scenario's patient behind a shared voice-style preamble; refuses to reply until the SIP call is active.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/review.py#L711">Call reviewer</a> (adaptive thinking on · JSON out): Drafts candidate clinic bugs with severity, timestamp and quote, plus a separate list of the patient bot's own mistakes.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/review.py#L1005">Issue grouper</a> (candidates → issues across calls): Groups every call's candidates into issues; code drops invented ids and keeps every candidate, severity from the worst.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/tests/test_persona.py#L52">Persona judge</a> (LLM-as-judge on the first reply): Grades whether the patient's first reply sounds like a caller and keeps hidden facts back.</li>
</ul>
<h2>Models</h2>
<ul>
<li>Claude Haiku 5.5 (default LLM_MODEL): The patient (thinking off, 200 tokens, cached system prompt) and the reviewer (thinking on, 16k / 48k tokens).</li>
<li>Claude Sonnet 5.5 (LLM_MODEL switch): Firmer persona steering; thinking is turned off with between_tools instead of disabled. The same switch moves soop review onto it.</li>
<li>GPT-4.1 mini (via LiveKit Inference)</li>
<li>Deepgram Flux (flux-general-en / -multi): Transcribes the clinic and decides when its turn ends (EOT 0.8); the eager signal at 0.5 starts the LLM early.</li>
<li>AssemblyAI U-3.6 Pro (STT_PROVIDER switch)</li>
<li>Inworld TTS-2 Flash (one voice per scenario): Speaks the patient's replies; also lists the account's voices for soop check.</li>
<li>Cartesia Sonic-3 (TTS_PROVIDER switch)</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/golden-docs/architecture.md?plain=1#L213">Silero VAD</a> (speaking state · away timer)</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/pipeline.py#L111">Adaptive interruption</a> (barge-in vs backchannel): LiveKit's hosted model tells a real interruption from an "mm-hmm"; the patient resumes after 1.5 s if nothing follows.</li>
</ul>
<h2>Tools</h2>
<ul>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/patient.py#L113">end_call</a> (LiveKit EndCallTool): The model's only tool: returns "thank them and say goodbye", waits for that to play, then deletes the room, which drops the SIP leg.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/artifacts.py#L149">ffmpeg</a> (--mp3 copy)</li>
</ul>
<h2>Services</h2>
<ul>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/dialer.py#L235">Campaign loop</a> (stops after 2 failures in a row): Places one call per scenario with chronological call ids, 5 s apart; a dead worker ends it at once.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L297">Call orchestrator</a> (spawn · dispatch · wait · hang up): Dispatches the call, waits until the room is gone and report.json exists, and hangs up on every way out, Ctrl+C included. call and campaign first run the preflight and spawn the worker.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/dialer.py#L142">Dialer</a> (dispatch · SIP request · waits): Builds the explicit agent dispatch and the CreateSIPParticipant request: ring ≤30 s, call ≤ the scenario's max_minutes.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/config.py#L41">Dial allowlist</a> (TEST_LINE is a code constant): The only dialable number lives in code and is checked against a one-entry allowlist at import and per request.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/worker.py#L39">LiveKit worker</a> (agent "soop-patient" · local): One job per dispatch: connects, starts the recorded session before dialing, dials the test line, closes when the callee leaves.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/pipeline.py#L45">Voice session</a> (STT → LLM → TTS · turn handling): The only module that builds a call's stages: Flux turn detection, adaptive interruptions, preemptive generation, 20 s away timer.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/patient.py#L194">Call mechanics</a> (idle nudge · barge-in · reply pause): What the patient does unprompted: "are you still there?", a scripted cut-in over the clinic, and deliberate silences.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/scenarios.py#L82">Scenario loader</a> (YAML → Scenario · voice check): Parses scenarios/NN-&lt;id&gt;.yaml, names the file and key in every error, and reports voices the TTS account lacks.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/artifacts.py#L47">Artifact writer</a> (on_session_end): Copies the two-channel recording out of the job's temp dir and writes the timed transcript and report.json last.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/latency.py#L69">Latency table</a> (p50 / max per stage): Turns each report.json into one row of reply-latency stages, then pools every turn of the listed calls.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/review.py#L282">Rubric prompt builder</a> (transcript · silences · other calls): Assembles the call, its scenario, silences over 4 s, bot latency and every other call's clinic lines against a fixed rubric.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/review.py#L526">Quote checker</a> (every quote looked up): Finds each quoted line in the transcript; a candidate whose words are elsewhere or nowhere gets a "Check" line.</li>
</ul>
<h2>Stores</h2>
<ul>
<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/config.py#L135">Settings (.env)</a> (keys · LLM / STT / TTS switches)</li>
<li><a href="https://github.com/luisegarduno/soop/tree/main/scenarios/">Scenario YAMLs</a> (scenarios/ · 16 personas)</li>
<li><a href="https://github.com/luisegarduno/soop/tree/main/recordings/">Call recordings</a> (call.ogg · transcript · report.json): One committed directory per call: two-channel Opus (clinic left, patient right), [m:ss] transcript, session report.</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/recordings/findings_overall.md">Candidate findings</a> (findings.md · findings_overall.md)</li>
<li><a href="https://github.com/luisegarduno/soop/blob/main/reports/bugs.md">Bug report</a> (reports/bugs.md · verified only)</li>
</ul>
<h2>External systems</h2>
<ul>
<li>LiveKit Cloud (dispatch · rooms · SIP)</li>
<li>Telnyx (outbound SIP trunk)</li>
<li>Clinic AI agent (the test line · system under test): The clinic's phone agent on a number set aside for automated tests. It greets first; the bot never dials anything else.</li>
<li>LiveKit Insights (session upload · 30 days)</li>
</ul>
<!-- map-fallback:end -->
</noscript>
</div>

<script type="module" src="map.js"></script>
