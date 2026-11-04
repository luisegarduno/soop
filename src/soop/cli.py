"""The `soop` command line.

soop check                                   keys, scenarios and the dial allowlist
soop call <scenario> [--call-id NN] [--mp3]  one call end to end: worker, dial, artifacts
soop worker                                  the worker in the foreground, for ...
soop dial <scenario> [--call-id NN] [--mp3]  ... one call through it from a second terminal
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

from livekit import api

from . import artifacts, config, dialer, scenarios
from .dialer import CallSpec, DialerError
from .scenarios import Scenario, ScenarioError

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
    commands.add_parser("worker", help="run the worker in the foreground, for `soop dial`")

    args = parser.parse_args(argv)
    if args.command == "check":
        return check()
    if args.command in ("call", "dial"):
        return call(
            args.scenario, call_id=args.call_id, mp3=args.mp3, spawn_worker=args.command == "call"
        )
    if args.command == "worker":
        return worker()
    parser.error(f"unknown command {args.command!r}")
    return 2  # parser.error exits; this keeps the return type honest


def _call_id(value: str) -> str:
    if not value.isdigit():
        raise argparse.ArgumentTypeError(f"expected a number such as 07, got {value!r}")
    return f"{int(value):02d}"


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

    if mp3:
        if shutil.which("ffmpeg"):
            report("ok", "ffmpeg", "found, for --mp3")
        else:
            report("FAIL", "ffmpeg", "not on PATH; --mp3 needs it")

    return 1 if failures else 0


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
        if not spawn_worker:
            if not _worker_ready(port):
                raise DialerError(f"no worker on port {port}; start one with `soop worker`")
            return _place_call(settings, scenario, spec, mp3=mp3, guard=None)

        if _worker_ready(port):
            raise DialerError(
                f"a worker is already running on port {port}; use `soop dial`, or stop it first"
            )
        process = _start_worker()
        try:
            _wait_until_ready(process, port)
            return _place_call(
                settings, scenario, spec, mp3=mp3, guard=lambda: _ensure_running(process)
            )
        finally:
            _stop_worker(process)
    except DialerError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


def _call_spec(settings: config.Settings, scenario: Scenario, call_id: str | None) -> CallSpec:
    spec = CallSpec(scenario.id, call_id or dialer.next_call_id(settings.recordings_dir))
    if taken := dialer.call_id_taken(settings.recordings_dir, spec.call_id):
        raise ValueError(f"call id {spec.call_id} is already used by {taken}")
    return spec


def _place_call(
    settings: config.Settings,
    scenario: Scenario,
    spec: CallSpec,
    *,
    mp3: bool,
    guard: Callable[[], None] | None,
) -> int:
    out_dir = settings.recordings_dir / spec.dir_name
    print(f"call {spec.call_id} · {scenario.id} · dialing {config.TEST_LINE}")
    try:
        asyncio.run(_dispatch_and_wait(settings, scenario, spec, out_dir, guard))
    except (api.ServerError, OSError) as e:  # OSError: the network, including timeouts
        raise DialerError(f"request to LiveKit failed: {e}") from e

    report = json.loads((out_dir / artifacts.REPORT).read_text(encoding="utf-8"))
    summary = report["call"]
    if mp3 and summary["audio"]:
        try:
            artifacts.to_mp3(out_dir / artifacts.CALL_AUDIO)
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"warning: no call.mp3 ({e}); call.ogg is complete", file=sys.stderr)
    duration = artifacts.clock(summary["duration_s"]) if summary["duration_s"] is not None else "?"
    print(
        f"call {spec.call_id} · {scenario.id} · {duration} · close: {summary['close_reason']} · "
        f"{report['latency']['turns']} patient turns"
    )
    print(f"{out_dir}/")
    if summary["dial_error"]:
        print(f"error: {summary['dial_error']}", file=sys.stderr)
        return 1
    if not summary["audio"]:
        print("error: the call left no audio; see the worker log above", file=sys.stderr)
        return 1
    return 0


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
            await dialer.wait_for_room_to_close(
                lkapi,
                spec.room,
                dialer.call_timeout_s(scenario.max_minutes),
                guard=guard,
                finished=report.exists,  # the job is over, even if it crashed and left the room
            )
        except dialer.CallOverrun:
            print("the call outlived its time limit; hanging up", file=sys.stderr)
            await _hang_up(lkapi, spec.room)
        except BaseException:  # Ctrl+C, a dead worker: never leave a call running
            await _hang_up(lkapi, spec.room)
            raise
        await dialer.wait_for_file(report, ARTIFACTS_TIMEOUT_S, guard=guard)
        await _hang_up(lkapi, spec.room)  # no-op when the job already deleted it


async def _hang_up(lkapi: api.LiveKitAPI, room: str) -> None:
    try:
        await dialer.hang_up(lkapi, room)
    except Exception as e:
        print(f"warning: could not delete room {room} to hang up: {e}", file=sys.stderr)


# --- The spawned worker ---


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
        raise DialerError(f"the worker exited with code {code}; its log is above")


def _stop_worker(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=WORKER_STOP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
