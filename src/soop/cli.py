"""The `soop` command line.

soop check                                   keys, scenarios and the dial allowlist
soop call <scenario> [--call-id NN] [--mp3]  one call end to end: worker, dial, artifacts
soop campaign [--only 02,11] [--from 05]     every scenario in order, one call at a time
soop worker                                  the worker in the foreground, for ...
soop dial <scenario> [--call-id NN] [--mp3]  ... one call through it from a second terminal
soop review <call ...> | --all               candidate findings.md next to each recording,
                                             then recordings/findings_overall.md across calls
soop review --overall                        only the findings_overall.md, from what is on disk
soop latency [call ...]                      the patient's reply latency, one row per call

A call is named by its number (08), a range of numbers (07-18) or its directory.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import aiohttp
from livekit import api

from . import artifacts, config, dialer, latency, scenarios
from .dialer import CallResult, CallSpec, DialerError
from .review import (
    BUG_REPORT,
    FINDINGS,
    OVERALL,
    Findings,
    ReviewResult,
    plural,
    review_calls,
    write_overall,
)
from .scenarios import Scenario, ScenarioError

CALL_HELP = (
    "a call's number (08), a range of numbers (07-18) or its directory "
    "(recordings/08-schedule-sunday-10am)"
)
WORKER_FILE = Path(__file__).with_name("worker.py")
WORKER_READY_TIMEOUT_S = 60.0  # spawn, import the plugins, register with LiveKit
WORKER_STOP_TIMEOUT_S = 30.0
ARTIFACTS_TIMEOUT_S = 120.0  # the job writes them after its session has closed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="soop",
        description="An outbound patient simulator that calls a clinic's AI phone agent.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    commands.add_parser("check", help="verify keys, scenarios and the dial allowlist")
    for name, help_text in (
        ("call", "place one call to the test line and save it under recordings/"),
        ("dial", "place one call through a worker already running in `soop worker`"),
    ):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("scenario", help="scenario id, e.g. refill-controlled-substance")
        sub.add_argument(
            "--call-id",
            type=_call_id,
            metavar="NN",
            help="call number (default: the next free one under recordings/)",
        )
        sub.add_argument("--mp3", action="store_true", help="also write call.mp3 (needs ffmpeg)")
    sub = commands.add_parser(
        "campaign", help="place one call per scenario, in order, through one worker"
    )
    sub.add_argument(
        "--only",
        type=_scenario_names,
        default=[],
        metavar="NN,NN",
        help="run only these scenarios (numbers such as 02 or ids), still in order",
    )
    sub.add_argument(
        "--from",
        dest="start",
        metavar="NN",
        help="start at this scenario (a number or an id), e.g. to resume a stopped campaign",
    )
    commands.add_parser("worker", help="run the worker in the foreground, for `soop dial`")
    sub = commands.add_parser(
        "review", help="draft candidate findings for calls into findings.md (not verified)"
    )
    sub.add_argument("calls", nargs="*", metavar="call", help=CALL_HELP)
    sub.add_argument("--all", dest="all_calls", action="store_true", help="every recorded call")
    sub.add_argument(
        "--overall",
        action="store_true",
        help=f"review no call; only regroup the {FINDINGS} files on disk into {OVERALL}",
    )
    sub = commands.add_parser(
        "latency", help="the patient bot's reply latency, one row per call (from report.json)"
    )
    sub.add_argument("calls", nargs="*", metavar="call", help=f"{CALL_HELP} (default: every call)")

    args = parser.parse_args(argv)
    if args.command == "check":
        return check()
    if args.command in ("call", "dial"):
        return call(
            args.scenario, call_id=args.call_id, mp3=args.mp3, spawn_worker=args.command == "call"
        )
    if args.command == "campaign":
        return campaign(only=args.only, start=args.start)
    if args.command == "worker":
        return worker()
    if args.command == "review":
        if bool(args.calls) + args.all_calls + args.overall != 1:
            parser.error("review: name the calls to review, or pass --all or --overall")
        return review(args.calls, all_calls=args.all_calls, overall_only=args.overall)
    if args.command == "latency":
        return latency_table(args.calls)
    parser.error(f"unknown command {args.command!r}")
    return 2  # parser.error exits; this keeps the return type honest


def _call_id(value: str) -> str:
    if not value.isdigit():
        raise argparse.ArgumentTypeError(f"expected a number such as 07, got {value!r}")
    return f"{int(value):02d}"


def _scenario_names(value: str) -> list[str]:
    names = [name.strip() for name in value.split(",") if name.strip()]
    if not names:
        raise argparse.ArgumentTypeError("expected scenario numbers or ids, such as 02,11")
    return names


# --- soop check ---


def check(*, mp3: bool = False) -> int:
    """Report on the environment, the dial allowlist and the scenarios. Exit 0 means ready."""
    config.load_env()
    failures = 0

    def report(status: str, subject: str, detail: str) -> None:
        nonlocal failures
        if status == "FAIL":
            failures += 1
        print(f"{status:<5} {subject:<10} {detail}")

    missing = config.missing_env(config.REQUIRED_ENV)
    if missing:
        report("FAIL", "env", f"missing {', '.join(missing)} (see .env.example)")
    else:
        report("ok", "env", ", ".join(config.REQUIRED_ENV))
        try:
            settings = config.load_settings()
        except config.ConfigError as e:
            report("FAIL", "env", str(e))
        else:
            needed = config.call_env(settings.stt_provider, settings.tts_provider)
            if absent := config.missing_env(needed):
                report(
                    "FAIL",
                    "env",
                    f"missing {', '.join(absent)}; needed to place calls (see .env.example)",
                )
            else:
                report("ok", "env", ", ".join(needed))
            report(
                "ok",
                "models",
                f"llm {settings.llm_model} · stt {settings.stt_provider} · "
                f"tts {settings.tts_provider}",
            )

    try:
        config.check_allowlist()
    except config.NotAllowedNumber as e:
        report("FAIL", "allowlist", str(e))
    else:
        report("ok", "allowlist", f"dials only {config.TEST_LINE}")

    try:
        found = scenarios.load_all()
    except ScenarioError as e:
        report("FAIL", "scenarios", str(e))
    else:
        report("ok", "scenarios", f"{len(found)} valid: {', '.join(s.id for s in found)}")
        _check_voices(found, report)

    if mp3:
        if shutil.which("ffmpeg"):
            report("ok", "ffmpeg", "found, for --mp3")
        else:
            report("FAIL", "ffmpeg", "not on PATH; --mp3 needs it")

    return 1 if failures else 0


def _check_voices(found: list[Scenario], report: Callable[[str, str, str], None]) -> None:
    """Every scenario's voice is one the Inworld account has and speaks its caller's language.
    Asks Inworld for its voice list, so it runs only when Inworld is the TTS and has a key."""
    if (os.environ.get("TTS_PROVIDER", "").strip() or "inworld") != "inworld":
        return  # Cartesia keeps its default voice (pipeline.build_tts)
    if config.missing_env(("INWORLD_API_KEY",)):
        return  # already reported as a missing variable
    from . import pipeline  # imports every provider plugin; only this check needs them

    try:
        voices = asyncio.run(pipeline.inworld_voices())
    except Exception as e:  # the network, a bad key: either way the voices are unconfirmed
        report("FAIL", "voices", f"could not list the Inworld account's voices: {e}")
        return
    if problems := scenarios.voice_problems(found, voices):
        for problem in problems:
            report("FAIL", "voices", problem)
        return
    others = sorted({f"{s.voice} ({s.language})" for s in found if s.language != "en"})
    detail = f"{len({s.voice for s in found})} voices, all in the Inworld account"
    report("ok", "voices", detail + (f"; non-English: {', '.join(others)}" if others else ""))


# --- soop worker ---


def worker_command() -> list[str]:
    """The framework's thin, non-deprecated runner; it finds `server` in worker.py."""
    return [sys.executable, "-m", "livekit.agents", "start", str(WORKER_FILE), "--dev"]


def worker() -> int:
    if check() != 0:
        return 1
    print("starting the worker; place calls from another terminal with `soop dial <scenario>`")
    sys.stdout.flush()
    os.execv(sys.executable, worker_command())  # never returns; Ctrl+C goes straight to the worker
    return 0


# --- soop call / soop dial ---


def call(scenario_id: str, *, call_id: str | None, mp3: bool, spawn_worker: bool) -> int:
    if check(mp3=mp3) != 0:
        return 1
    settings = config.load_settings()
    try:
        scenario = scenarios.load(scenario_id)
        spec = _call_spec(settings, scenario, call_id)
    except (ScenarioError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    port = settings.worker_port
    try:
        if spawn_worker:
            with _spawned_worker(port) as guard:
                result = asyncio.run(_place_call(settings, scenario, spec, guard))
        else:
            if not _worker_ready(port):
                raise DialerError(f"no worker on port {port}; start one with `soop worker`")
            result = asyncio.run(_place_call(settings, scenario, spec, None))
    except DialerError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130

    audio = result.out_dir / artifacts.CALL_AUDIO
    if mp3 and audio.is_file():
        try:
            artifacts.to_mp3(audio)
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"warning: no call.mp3 ({e}); call.ogg is complete", file=sys.stderr)
    _print_result(result)
    return 0 if result.ok else 1


def _call_spec(settings: config.Settings, scenario: Scenario, call_id: str | None) -> CallSpec:
    spec = CallSpec(scenario.id, call_id or dialer.next_call_id(settings.recordings_dir))
    if taken := dialer.call_id_taken(settings.recordings_dir, spec.call_id):
        raise ValueError(f"call id {spec.call_id} is already used by {taken}")
    return spec


async def _place_call(
    settings: config.Settings,
    scenario: Scenario,
    spec: CallSpec,
    guard: Callable[[], None] | None,
) -> CallResult:
    """Dispatch one call, wait for it to end and for its artifacts, and read them back."""
    out_dir = settings.recordings_dir / spec.dir_name
    print(f"call {spec.call_id} · {scenario.id} · dialing {config.TEST_LINE}", flush=True)
    try:
        await _dispatch_and_wait(settings, scenario, spec, out_dir, guard)
    except (api.ServerError, OSError, aiohttp.ClientError) as e:
        # OSError: the network, timeouts included. aiohttp.ClientError: what LiveKit's client
        # re-raises as aiohttp's own, some of which are not OSErrors (ServerDisconnectedError).
        raise DialerError(f"request to LiveKit failed: {e}") from e
    return artifacts.read_call(out_dir, spec)


def _print_result(result: CallResult) -> None:
    duration = artifacts.clock(result.duration_s) if result.duration_s is not None else "?"
    print(
        f"call {result.call.call_id} · {result.call.scenario} · {duration} · "
        f"close: {result.close_reason or '?'} · "
        f"{result.turns if result.turns is not None else '?'} patient turns"
    )
    print(f"{result.out_dir}/", flush=True)
    if result.error:
        print(f"error: {result.error}", file=sys.stderr, flush=True)


async def _dispatch_and_wait(
    settings: config.Settings,
    scenario: Scenario,
    spec: CallSpec,
    out_dir: Path,
    guard: Callable[[], None] | None,
) -> None:
    async with api.LiveKitAPI(
        settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret
    ) as lkapi:
        report = out_dir / artifacts.REPORT
        await dialer.create_dispatch(lkapi, settings.agent_name, spec)
        try:
            try:
                await dialer.wait_for_room_to_close(
                    lkapi,
                    spec.room,
                    dialer.call_timeout_s(scenario.max_minutes),
                    guard=guard,
                    finished=report.exists,  # the job is over, even if it crashed and left the room
                )
            except dialer.CallOverrun:
                # Deleting the room is what ends the job, so hang up before waiting for its report.
                print("the call outlived its time limit; hanging up", file=sys.stderr)
                await _hang_up(lkapi, spec.room)
            await dialer.wait_for_file(report, ARTIFACTS_TIMEOUT_S, guard=guard)
        finally:
            # Every way out, Ctrl+C, a dead worker and a missing report included: never leave a
            # call running. A no-op when the job or the overrun branch already deleted the room.
            await _hang_up(lkapi, spec.room)


async def _hang_up(lkapi: api.LiveKitAPI, room: str) -> None:
    try:
        await dialer.hang_up(lkapi, room)
    except Exception as e:
        print(f"warning: could not delete room {room} to hang up: {e}", file=sys.stderr)


# --- soop campaign ---


def campaign(*, only: list[str], start: str | None) -> int:
    """`soop call` in a loop around one worker: every selected scenario, in order."""
    if check() != 0:
        return 1
    settings = config.load_settings()
    try:
        planned = scenarios.select(scenarios.load_all(), only=only, start=start)
    except ScenarioError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not planned:
        print("error: no scenario matches both --only and --from", file=sys.stderr)
        return 2
    print(
        f"campaign: {len(planned)} calls, one at a time: scenarios {_numbers(planned)}", flush=True
    )

    results: list[CallResult] = []

    def on_result(result: CallResult) -> None:
        results.append(result)
        _print_result(result)

    status = 0
    try:
        with _spawned_worker(settings.worker_port) as guard:
            asyncio.run(
                dialer.run_campaign(
                    planned,
                    lambda scenario, spec: _place_call(settings, scenario, spec, guard),
                    settings.recordings_dir,
                    on_result=on_result,
                )
            )
    except DialerError as e:  # the worker died or never registered
        print(f"error: {e}", file=sys.stderr)
        status = 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        status = 130

    failed = [r for r in results if not r.ok]
    not_run = planned[len(results) :]
    if results:
        print(f"\n{_campaign_table(results)}\n")
        for r in failed:
            print(f"call {r.call.call_id} failed: {r.error}")
    print(f"{len(results)} of {len(planned)} calls placed, {len(failed)} failed")
    if not_run:
        if status == 0:
            print(f"stopped after {dialer.CAMPAIGN_MAX_FAILURES_IN_A_ROW} failed calls in a row")
        resume = f"--only {_numbers(not_run, ',')}" if only else f"--from {not_run[0].number:02d}"
        print(f"scenarios not run: {_numbers(not_run)}; resume with `soop campaign {resume}`")
    if status:
        return status
    return 1 if failed or not_run else 0


def _numbers(planned: list[Scenario], sep: str = ", ") -> str:
    return sep.join(f"{s.number:02d}" for s in planned)


def _campaign_table(results: list[CallResult]) -> str:
    """One row per call: call id · scenario · duration · close reason · directory."""
    rows = [("call", "scenario", "duration", "close", "directory")]
    for r in results:
        duration = artifacts.clock(r.duration_s) if r.duration_s is not None else "-"
        close = "FAILED" if r.error else r.close_reason or "-"
        rows.append((r.call.call_id, r.call.scenario, duration, close, f"{r.out_dir}/"))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]) - 1)]
    return "\n".join(
        "  ".join([*(c.ljust(w) for c, w in zip(row[:-1], widths, strict=True)), row[-1]])
        for row in rows
    )


# --- soop review ---


def review(names: list[str], *, all_calls: bool, overall_only: bool = False) -> int:
    """Draft findings.md for each call: candidates for a person to check against the audio.
    Then group the candidates of every call into recordings/findings_overall.md, one row per
    issue; with `overall_only`, do just that, from the findings.md files already written.

    Needs only ANTHROPIC_API_KEY, not the LiveKit credentials, so it does not load the full
    Settings; LLM_MODEL picks the model, as it does for the patient.
    """
    config.load_env()
    if missing := config.missing_env(("ANTHROPIC_API_KEY",)):
        print(f"error: missing {', '.join(missing)} (see .env.example)", file=sys.stderr)
        return 1
    recordings = config.Settings.recordings_dir
    every_call = dialer.call_dirs(recordings)
    try:
        targets = _named_calls(recordings, names)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if all_calls:
        targets = every_call
    if not every_call:
        print(f"error: no calls under {recordings}/", file=sys.stderr)
        return 2

    model = os.environ.get("LLM_MODEL", "").strip() or config.Settings.llm_model
    try:
        reviewed_all = overall_only or _review_each(targets, every_call, model)
        print(f"\ngrouping every call's candidates into {recordings / OVERALL}", flush=True)
        overall = asyncio.run(write_overall(recordings, every_call, model=model))
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130

    if overall.error:
        print(f"error: {OVERALL} not rewritten: {overall.error}", file=sys.stderr)
        return 1
    print(
        f"{overall.path}: {plural(overall.candidates, 'candidate')} in "
        f"{plural(len(overall.issues), 'issue')} ({overall.summary()})"
    )
    print(
        f"None of them is verified: play {artifacts.CALL_AUDIO} at a row's Listen first moment "
        f"before promoting it to {BUG_REPORT}."
    )
    return 0 if reviewed_all else 1


def _review_each(targets: list[Path], every_call: list[Path], model: str) -> bool:
    """Review `targets` one findings.md each; True if every one was written."""
    print(f"reviewing {len(targets)} call(s) with {model}", flush=True)
    results = asyncio.run(
        review_calls(targets, context=every_call, model=model, on_result=_print_review)
    )
    done = [r for r in results if r.findings is not None]
    everything = Findings(tuple(c for r in done for c in r.findings.clinic))
    prompt_tokens = sum(r.usage.prompt_tokens for r in done if r.usage)
    completion_tokens = sum(r.usage.completion_tokens for r in done if r.usage)
    print(
        f"\n{len(done)} of {len(results)} calls reviewed: "
        f"{plural(len(everything.clinic), 'candidate')} ({everything.summary()}); "
        f"{prompt_tokens:,} tokens in, {completion_tokens:,} out"
    )
    return len(done) == len(results)


_CALL_RANGE = re.compile(r"(?P<first>[0-9]+)-(?P<last>[0-9]+)")


def _named_calls(recordings: Path, names: list[str]) -> list[Path]:
    """The call directories `names` refer to, in the order given; a range such as "07-18"
    expands to every call numbered from 07 to 18, early ones included, in call order."""
    found: list[Path] = []
    for name in names:
        if span := _CALL_RANGE.fullmatch(name):
            first, last = int(span["first"]), int(span["last"])
            calls = [
                d for d in dialer.call_dirs(recordings) if first <= dialer.call_number(d) <= last
            ]
            if not calls:
                raise ValueError(f"no call numbered {name} under {recordings}/")
            found += calls
        else:
            found.append(_call_dir(recordings, name))
    return list(dict.fromkeys(found))


def _call_dir(recordings: Path, name: str) -> Path:
    """A call named by its number ("08") or by its directory."""
    if name.isdigit():
        if found := dialer.call_id_taken(recordings, name):
            return found
        raise ValueError(f"no call {int(name):02d} under {recordings}/")
    path = Path(name)
    if not (path / artifacts.REPORT).is_file():
        raise ValueError(f"{path}/ holds no {artifacts.REPORT}; is it a call's directory?")
    return path


def _print_review(result: ReviewResult) -> None:
    if result.findings is None:
        print(f"{result.call_dir.name}: no findings: {result.error}", file=sys.stderr, flush=True)
        return
    findings = result.findings
    print(
        f"{result.call_dir.name} · {plural(len(findings.clinic), 'candidate')} "
        f"({findings.summary()}) · {plural(len(findings.patient), 'patient note')} · "
        f"{result.call_dir / FINDINGS}",
        flush=True,
    )


# --- soop latency ---


def latency_table(names: list[str]) -> int:
    """One row per call from its report.json, then every turn of those calls pooled: the
    table the iteration log quotes before and after a change. Reads files only."""
    recordings = config.Settings.recordings_dir
    try:
        targets = _named_calls(recordings, names) if names else dialer.call_dirs(recordings)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not targets:
        print(f"error: no calls under {recordings}/", file=sys.stderr)
        return 2

    rows: list[latency.Row] = []
    reports: list[dict] = []
    for call_dir in targets:
        try:
            report = json.loads((call_dir / artifacts.REPORT).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"warning: {call_dir.name} left out: {e}", file=sys.stderr)
            continue
        reports.append(report)
        rows.append(latency.call_row(report, group=_group(recordings, call_dir)))
    print(latency.render_table(rows, latency.pooled_row(reports) if reports else None))
    print(
        "\nseconds · e2e: the clinic stops talking → the patient starts · eot: end of turn "
        "committed · llm: first token · tts: first audio · last row: every turn pooled"
    )
    return 0 if len(reports) == len(targets) else 1


def _group(recordings: Path, call_dir: Path) -> str | None:
    """The grouping directory a call was moved into ("early"), or None for recordings/NN-…/."""
    parent = call_dir.resolve().parent
    return None if parent == recordings.resolve() else parent.name


# --- The spawned worker ---


@contextmanager
def _spawned_worker(port: int) -> Iterator[Callable[[], None]]:
    """Start the worker, wait until it has registered with LiveKit, and stop it on the way out.

    Yields a guard that raises `WorkerExited` once the worker process has died.
    """
    if _worker_ready(port):
        raise DialerError(
            f"a worker is already running on port {port}; stop it first "
            "(or place single calls through it with `soop dial`)"
        )
    process = _start_worker()
    try:
        _wait_until_ready(process, port)
        yield lambda: _ensure_running(process)
    finally:
        _stop_worker(process)


def _start_worker() -> subprocess.Popen[bytes]:
    # A session of its own, so Ctrl+C reaches only this process, which hangs up the call
    # before it stops the worker.
    return subprocess.Popen(worker_command(), start_new_session=True)


def _worker_ready(port: int) -> bool:
    """GET / on the worker's health port answers 200 once it has registered with LiveKit."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
            return response.status == 200
    except OSError:  # refused, 503 while registering, timeout
        return False


def _wait_until_ready(process: subprocess.Popen[bytes], port: int) -> None:
    deadline = time.monotonic() + WORKER_READY_TIMEOUT_S
    while not _worker_ready(port):
        _ensure_running(process)
        if time.monotonic() > deadline:
            raise DialerError(f"the worker did not register within {WORKER_READY_TIMEOUT_S:.0f} s")
        time.sleep(0.5)


def _ensure_running(process: subprocess.Popen[bytes]) -> None:
    if (code := process.poll()) is not None:
        raise dialer.WorkerExited(f"the worker exited with code {code}; its log is above")


def _stop_worker(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=WORKER_STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
