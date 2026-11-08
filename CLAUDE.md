# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

soop is a patient simulator. It places real outbound phone calls (Python 3.12, uv, LiveKit Agents
1.8, Telnyx SIP) to a clinic's AI phone agent, plays a scripted patient, and saves a recording, a
transcript and a latency report of each call so the clinic agent's bugs can be cited by timestamp.
Setup and usage are in `README.md`, the one-time Telnyx trunk setup is in
`golden-docs/telnyx-setup.md`, and the reasoning behind each choice and the dated iteration log are
in `golden-docs/architecture.md`.

## Project map

- `src/soop/cli.py`: the `soop` subcommands, and starting and stopping the worker subprocess.
- `src/soop/dialer.py`: dispatches calls, assigns call ids, builds the SIP request, waits for a call to end, and runs the campaign loop.
- `src/soop/worker.py`: the LiveKit worker. Each job starts the session, dials, and saves the call when it ends.
- `src/soop/pipeline.py`: the only module that builds a call's stages (STT, LLM, TTS, turn handling).
- `src/soop/patient.py`: `PatientAgent`, made of the shared `PREAMBLE` plus the scenario persona. It also holds the call mechanics (idle nudge, barge-in, pause before a reply).
- `src/soop/scenarios.py`: parses and strictly validates `scenarios/NN-<id>.yaml` into a `Scenario`.
- `src/soop/artifacts.py`: writes and reads back `call.ogg`, `transcript.txt` and `report.json`.
- `src/soop/review.py`: `soop review`. Claude drafts each call's `findings.md` and the grouped `findings_overall.md`.
- `src/soop/latency.py`: `soop latency`. Pure functions over report dicts.
- `src/soop/config.py`: settings from `.env`, the dial allowlist, and the registered test identity.
- `scenarios/`: the 16 caller scenarios. The `NN` prefix is campaign order; the rest of the file name is the scenario id.
- `recordings/NN-<scenario>/`: committed evidence for each call. `recordings/early/` holds check calls 02–06.
- `reports/bugs.md`: the bug report, verified by a person.
- `golden-docs/`: `architecture.md` (why each choice was made, and the iteration log) and `telnyx-setup.md` (the one-time trunk setup).
- `docs/`: the MkDocs site, configured in `mkdocs.yml`. `docs/architecture.md` includes `golden-docs/architecture.md`, and `docs/codebase-map/` is the interactive map: the curated `soop-map.json`, its precomputed geometry `soop-map.layout.json`, its viewer (`map.js`, `layout.js`, `graph.js`, `links.js`, `map.css`), the vendors' logos and a vendored ELK.
- `scripts/validate_map.py`: checks `soop-map.json` against its contract, moves its line pins, and writes the lists generated from it.
- `scripts/layout_map.mjs`: lays the map out in Node with the vendored ELK and writes `soop-map.layout.json`, so the page draws without running ELK.
- `tests/`: pytest. `tests/fixtures/` holds sample report and transcript files, and `code_urls.json`, the code links both the viewer and the validator must build. `tests/js/` holds the map viewer's Node tests.

**Inverted roles:** in LiveKit's terms, the session's "user" is the clinic agent (the callee) and
the "assistant" is our patient bot. `artifacts.py` translates this: user is `CLINIC` and the left
channel of `call.ogg`; assistant is `PATIENT` and the right channel.

<important if="you need to run commands to install, lint, test, or use the soop CLI">

Run from the repository root: `scenarios/` and `recordings/` are resolved relative to the working
directory.

| Command | What it does |
|---|---|
| `uv sync` | Install dependencies |
| `uv run ruff check . && uv run ruff format --check .` | Lint and check formatting (CI runs both) |
| `ANTHROPIC_API_KEY= uv run pytest` | The offline suite. The persona tests skip themselves. CI runs it with no keys. |
| `uv run pytest tests/test_dialer.py::test_first_call_is_01` | Run a single test |
| `uv run pytest tests/test_persona.py -s` | Real Claude plus a LiveKit Inference judge (under a cent) |
| `uv run soop check` | Checks keys, scenarios, the allowlist and Inworld voices. Uses the network but places no phone call. |
| `uv run soop call <scenario-id> [--call-id NN] [--mp3]` | Places **one real phone call** and starts the worker itself |
| `uv run soop campaign [--only 02,11] [--from 05]` | Places **a real call for every scenario**, one at a time |
| `uv run soop worker` + `uv run soop dial <scenario-id>` | The two-terminal loop: the worker in the foreground, and a call placed through it |
| `uv run soop review --all \| <calls> \| --overall` | Drafts findings with the **Claude API** (a few cents) |
| `uv run soop latency [calls]` | Offline. Prints one latency row per call from its `report.json`. |
| `uv run python scripts/validate_map.py` | Checks the codebase map. `--emit-pins` moves each `sourceRef` to the line holding its `sourceMatch`; `--emit-fallback` rewrites the no-JavaScript list in `docs/codebase-map/index.md` (the two combine); `--emit-icons` rewrites `icons/manifest.json` after a logo is added or removed |
| `node scripts/layout_map.mjs [--check]` | Lays out the codebase map and writes `soop-map.layout.json`; `--check` only compares, as CI does. Node 24, no dependencies |
| `node --test 'tests/js/*.test.mjs'` | The map viewer's JavaScript tests (the glob is quoted for Node to expand) |
| `uv run --group docs mkdocs serve` | Serves the docs site and the codebase map at <http://127.0.0.1:8000/soop/> |
| `uv run --locked --group docs mkdocs build --strict` | Builds the docs site as CI does |
</important>

<important if="you are about to run soop call, campaign, dial, worker, or review">
These commands dial a real phone line or spend API money. Run them only when the user asks.
</important>

<important if="you are changing config.py, dialer.py, or worker.py, or anything that decides which number is dialed or how long a call may run">

- `config.TEST_LINE` is the only number the project may dial.
- `check_allowlist()` runs when `config.py` is imported, and `dialer.sip_request()` always passes the
  number through `assert_dialable()`.
- Never make the destination configurable. Never add a number to `ALLOWED_NUMBERS`. Never touch
  `PRODUCTION_LINE` except to refuse it.
- Calls are capped at `MAX_CALL_MINUTES = 5`, and ringing is capped by `RINGING_TIMEOUT_S`.
</important>

<important if="you are changing how a call is dispatched, placed, waited on, or saved (cli.py, dialer.py, worker.py, artifacts.py)">

The CLI side never joins the call. It only uses LiveKit's server API.

1. `soop call` starts the worker with
   `python -m livekit.agents start src/soop/worker.py --dev` on port 8089 and polls `GET /` until
   it returns 200.
2. The CLI creates an explicit dispatch. Its metadata is `CallSpec` JSON (`{scenario, call_id}`),
   and the room is named `soop-NN-<scenario>`.
3. The job connects and starts the session (STT and recording are already running), then sends
   `CreateSIPParticipant`.
4. When the session closes, the room is deleted. The `on_session_end` hook,
   `artifacts.save_call`, copies the recording out of the job's temporary directory and writes the
   call's files. `report.json` is written last, so its presence marks the directory complete.
5. The CLI waits until the room is gone and `report.json` exists. A written `report.json` also ends
   the wait for the room, because a crashed job deletes no room.

Other details:

- A failed dial is recorded with `ctx.tagger.fail()` and lands in `report.json` as
  `call.dial_error`.
- `worker.py` loads settings and builds the `AgentServer` when it is imported.
</important>

<important if="you are changing call numbering or the campaign loop">

- Call ids are assigned in chronological order across `recordings/` and the grouping directories
  one level down, such as `early/`. An id is never reused.
- A campaign stops after two failures in a row. `WorkerExited` ends it at once.
</important>

<important if="you are changing providers, the LLM, or turn-handling settings in pipeline.py">

- `PatientLLM` forces thinking off. The value that does this differs by model family
  (`THINKING_OFF`); the wrong one returns a 400 on every reply.
- Never pass `temperature`. The 5.5 models reject non-default sampling.
- Before changing a threshold, endpointing, interruption or preemptive-generation setting, read
  its comment and the iteration log in `golden-docs/architecture.md`.
- A pipeline change is judged by the `uv run soop latency` table for the calls before and after
  it, and the log records both tables.
</important>

<important if="you are changing a tuned constant, timeout, or threshold anywhere in src/soop">
Each tuned value carries a comment that says why it has that value. When calls moved it, the comment
cites the call numbers and the measurement. Update the comment when you change the value.
</important>

<important if="you are changing the patient's prompt or behaviour in patient.py">

- The instructions are `PREAMBLE`, then the scenario's goal, then its persona. `{name}` and `{dob}`
  are filled from `config.REGISTERED_PATIENT`, but only for `identity: registered` scenarios.
- `on_user_turn_completed` refuses to reply until the SIP participant's `sip.callStatus` is
  `active`, so the bot never answers the ringback.
- `CallMechanics` handles the idle nudge, the barge-in and the pause before a reply. The nudge and
  the barge-in respond to `user_state_changed`, which reports the clinic agent's speech and silence;
  the pause runs inside `on_user_turn_completed`.
- With no room (text mode, which `tests/test_persona.py` uses), `room_io` raises `RuntimeError`
  and the mechanics stay off.
</important>

<important if="you are adding or editing a scenario YAML file or a scenario key">

- `persona:` holds LiveKit's simulation persona block word for word: PERSONA, OPENING LINE, FACTS,
  DO IN ORDER, REACTIONS, HIDDEN TRUTH.
- An unknown key is a validation error. A new key needs `_KNOWN_KEYS`, the `Scenario` dataclass
  and `_parse` updated, and `review.caller_mechanics` too if the reviewer should know about it.
- Run `uv run soop check` afterwards. It also checks that the voice exists and speaks the
  scenario's `language`.
</important>

<important if="you are working on soop review, findings.md, findings_overall.md, or reports/bugs.md">

- Unlike the patient, the reviewer keeps Claude's thinking on.
- It asks for JSON and checks each quote against the transcript.
- Its output is leads, not findings. Code never writes `reports/bugs.md`; a person adds an entry
  only after hearing the issue in `call.ogg`. That file's header gives the process and the entry
  format.
</important>

<important if="you are about to modify, move, regenerate, or delete anything under recordings/">
The recordings are committed evidence that `reports/bugs.md` and the iteration log cite by call
number and timestamp. Don't renumber, regenerate or delete them.
</important>

<important if="you are changing code in src/soop or tests/test_persona.py, editing golden-docs/architecture.md, or editing anything under docs/codebase-map/">

- `docs/codebase-map/soop-map.json` is written by hand. Each part's `sourceRef` pins its code as
  `path:line` (or a bare path), its `sourceMatch` is text found on that one line and nowhere else
  in the file, and its `detail` says what that code does.
- When lines move, `tests/test_codebase_map.py` fails and names each pin whose line no longer
  holds its `sourceMatch`. Run `uv run python scripts/validate_map.py --emit-pins --emit-fallback`:
  it moves each pin to the line that holds its text, then rewrites the no-JavaScript list in
  `docs/codebase-map/index.md`. A renamed function needs its `sourceMatch` changed by hand, and so
  does any `detail` or edge the change makes untrue.
- After any change to `soop-map.json` (moving a pin included), `layout.js` or `graph.js`, run
  `node scripts/layout_map.mjs`. It rewrites `soop-map.layout.json`, the geometry the page draws
  without running ELK, and CI fails until the file matches.
</important>

<important if="you are writing or modifying tests">

- pytest-asyncio runs in `auto` mode, so async tests need no marker.
- Offline tests drive LiveKit through fakes: `SimpleNamespace` participants and fake sessions. See
  `tests/test_patient.py` for the pattern.
- `tests/test_persona.py` is the only test that calls real APIs. It loads `.env` itself and skips
  when keys are missing. Set `LIVEKIT_EVALS_VERBOSE=1` to print the conversation.
</important>

<important if="you are writing a git commit message">
Use Conventional Commits with a scope and a capitalized summary, for example
`fix(pipeline): Match the thinking-off value by model family`.
</important>
