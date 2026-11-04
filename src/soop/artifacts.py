"""What a call leaves on disk: recordings/NN-<scenario>/{call.ogg, transcript.txt, report.json}.

LiveKit names the two sides from the agent's point of view: its "user" is whoever the agent
talks to and its "assistant" is the agent itself. Here the agent is the patient, so the "user"
is the clinic's phone agent. This module owns that inversion (user → CLINIC, assistant →
PATIENT, and the recorder's channel 0 / channel 1 → left = clinic, right = patient) so nothing
else in the project has to think about it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from pathlib import Path
from statistics import median
from typing import Any

from livekit.agents import JobContext

from . import config, scenarios
from .dialer import CallResult, CallSpec
from .scenarios import Scenario

logger = logging.getLogger("soop.artifacts")

CALL_AUDIO = "call.ogg"
TRANSCRIPT = "transcript.txt"
REPORT = "report.json"  # written last: its presence means the call's directory is complete

LABELS = {"user": "CLINIC", "assistant": "PATIENT"}
CHANNELS = "left channel = clinic agent (callee), right channel = patient bot (caller)"

# Per-turn latencies from ChatMessage.metrics, and the side of the conversation that carries each.
LATENCY_METRICS = {
    "e2e_latency": "assistant",  # clinic stops talking → patient starts talking
    "end_of_turn_delay": "user",  # clinic stops talking → turn committed
    "llm_node_ttft": "assistant",
    "tts_node_ttfb": "assistant",
}


async def save_call(ctx: JobContext) -> None:
    """`on_session_end` hook: the session is closed and its recording is still on disk.

    The job's temporary directory, recording included, is deleted after the shutdown callbacks,
    so the audio is copied out here rather than later.
    """
    call = CallSpec.from_metadata(ctx.job.metadata)
    try:
        session_report = ctx.make_session_report()
    except RuntimeError as e:  # the job gave up before starting a session
        logger.warning("nothing to save for call %s: %s", call.call_id, e)
        return

    scenario = scenarios.load(call.scenario)
    out_dir = config.Settings.recordings_dir / call.dir_name  # a fixed default, not from .env
    audio = session_report.audio_recording_path
    if audio is not None and not audio.is_file():
        audio = None
    dial_error = ctx.tagger.outcome_reason if ctx.tagger.outcome == "fail" else None

    report = build_report(
        session_report.to_dict(),
        call,
        scenario,
        audio=CALL_AUDIO if audio else None,
        dial_error=dial_error,
    )
    await asyncio.to_thread(write_call, out_dir, report, audio)
    logger.info("saved call %s to %s", call.call_id, out_dir)


def build_report(
    report: dict[str, Any],
    call: CallSpec,
    scenario: Scenario,
    *,
    audio: str | None,
    dial_error: str | None = None,
) -> dict[str, Any]:
    """`SessionReport.to_dict()` plus two keys of ours: `call` (who, when, how it ended) and
    `latency` (per-turn medians and maxima)."""
    duration_ms = report.get("duration_ms")
    started = report.get("audio_recording_started_at")
    if started is None and duration_ms is not None and report.get("timestamp") is not None:
        started = report["timestamp"] - duration_ms / 1000
    close_reason = report.get("close_reason")
    return {
        **report,
        "call": {
            "id": call.call_id,
            "scenario": scenario.id,
            "label": scenario.label,
            "category": scenario.category,
            "started_at": (
                datetime.fromtimestamp(started).astimezone().isoformat(timespec="seconds")
                if started is not None
                else None
            ),
            "duration_s": round(duration_ms / 1000, 1) if duration_ms is not None else None,
            "close_reason": close_reason.removeprefix("CR_") if close_reason else None,
            "audio": audio,
            "dial_error": dial_error,
        },
        "latency": latency_summary(report),
    }


def write_call(out_dir: Path, report: dict[str, Any], audio: Path | None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    if audio is not None:
        shutil.copyfile(audio, out_dir / CALL_AUDIO)
    (out_dir / TRANSCRIPT).write_text(render_transcript(report), encoding="utf-8")
    partial = out_dir / f"{REPORT}.partial"
    partial.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    partial.replace(out_dir / REPORT)


def read_call(out_dir: Path, call: CallSpec) -> CallResult:
    """Read a finished call back from its directory. It failed unless the directory holds a
    report of an answered call and a non-empty call.ogg."""
    try:
        report = json.loads((out_dir / REPORT).read_text(encoding="utf-8"))
        summary = report["call"]
    except FileNotFoundError:
        return CallResult(call, out_dir, error=f"the call left no {REPORT} in {out_dir}/")
    except (OSError, ValueError, KeyError, TypeError) as e:
        return CallResult(call, out_dir, error=f"unreadable {out_dir / REPORT}: {e}")

    audio = out_dir / CALL_AUDIO
    error = summary.get("dial_error")
    if error is None and not (summary.get("audio") and audio.is_file() and audio.stat().st_size):
        error = "the call left no audio; see the worker log"
    return CallResult(
        call,
        out_dir,
        duration_s=summary.get("duration_s"),
        close_reason=summary.get("close_reason"),
        turns=report.get("latency", {}).get("turns"),
        error=error,
    )


def to_mp3(ogg: Path) -> Path:
    """An MP3 copy next to the OGG, for players without Opus support. The OGG stays canonical."""
    mp3 = ogg.with_suffix(".mp3")
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-i", str(ogg), "-b:a", "64k", str(mp3)],
        check=True,
    )
    return mp3


# --- The transcript ---


@dataclass
class _Line:
    offset: float  # seconds from the start of call.ogg
    label: str
    text: str
    tags: list[str] = field(default_factory=list)

    def render(self) -> str:
        tags = " ".join(f"[{tag}]" for tag in self.tags)
        text = f"{self.text}   {tags}" if self.text and tags else self.text or tags
        return f"[{clock(self.offset)}] {self.label:<8} {text}"


def render_transcript(report: dict[str, Any], tz: tzinfo | None = None) -> str:
    """Both sides of the call, labelled from the patient bot's point of view.

    Each line is offset from the start of the recording (`started_speaking_at` minus
    `audio_recording_started_at`, falling back to the message's `created_at`), so "[1:23]" is
    the same moment in call.ogg. `tz` sets the zone of the header's start time (default: local).
    """
    call = report["call"]
    started = None
    if call["started_at"]:
        started = datetime.fromisoformat(call["started_at"]).astimezone(tz)
    header = [
        f"call {call['id']}",
        call["scenario"],
        f"{started:%Y-%m-%d %H:%M %Z}".strip() if started else "start unknown",
        clock(call["duration_s"]) if call["duration_s"] is not None else "duration unknown",
        f"close: {call['close_reason'] or 'unknown'}",
    ]
    lines = ["# " + " · ".join(header)]
    lines.append(f"# audio: {call['audio']} — {CHANNELS}" if call["audio"] else "# audio: none")
    if call.get("dial_error"):
        lines.append(f"# dial: {call['dial_error']}")
    lines.append("")

    items = report.get("chat_history", {}).get("items", [])
    lines.extend(line.render() for line in _conversation(items, recording_start(report)))
    return "\n".join(lines) + "\n"


def recording_start(report: dict[str, Any]) -> float | None:
    """When call.ogg starts, as a Unix time: the zero of every [m:ss] offset. Without a
    recording, the call's start time stands in."""
    origin = report.get("audio_recording_started_at")
    if origin is None and report["call"]["started_at"]:
        origin = datetime.fromisoformat(report["call"]["started_at"]).timestamp()
    return origin


def _conversation(items: list[dict[str, Any]], origin: float | None) -> list[_Line]:
    lines: list[_Line] = []
    last_patient: _Line | None = None
    pending_tools: list[tuple[str, dict[str, Any]]] = []

    for item in items:
        if item.get("type") == "function_call":
            pending_tools.append((item["name"], item))
            continue
        if item.get("type") != "message" or item.get("role") not in LABELS:
            continue  # instructions, tool outputs, config updates, handoffs
        text = " ".join(" ".join(c for c in item.get("content", []) if isinstance(c, str)).split())
        if not text:
            continue
        line = _Line(_offset(item, origin), LABELS[item["role"]], text)
        if item.get("interrupted"):
            line.tags.append("interrupted")
        if item["role"] == "assistant":
            # A tool such as end_call is called first and then speaks (the goodbye), so the
            # tag belongs on the patient's next line.
            line.tags.extend(name for name, _ in pending_tools)
            pending_tools.clear()
            last_patient = line
        lines.append(line)

    if pending_tools:  # called after the patient's last words, with nothing spoken after
        if last_patient is not None:
            last_patient.tags.extend(name for name, _ in pending_tools)
        else:
            name, item = pending_tools[0]
            lines.append(_Line(_offset(item, origin), LABELS["assistant"], "", [name]))

    lines.sort(key=lambda line: line.offset)  # stable: equal offsets keep conversation order
    return lines


def _offset(item: dict[str, Any], origin: float | None) -> float:
    started = item.get("metrics", {}).get("started_speaking_at") or item.get("created_at")
    if started is None or origin is None:
        return 0.0
    return max(0.0, started - origin)


def clock(seconds: float) -> str:
    """m:ss, truncated the way a player's position display truncates: 3.9 s is 0:03."""
    whole = int(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


# --- Latency ---


def latency_summary(report: dict[str, Any]) -> dict[str, Any]:
    """Median and worst case of each per-turn latency in seconds; `turns` counts patient replies."""
    summary: dict[str, Any] = {"turns": patient_turns(report)}
    for name in LATENCY_METRICS:
        summary[name] = p50_max(turn_values(report, name))
    return summary


def patient_turns(report: dict[str, Any]) -> int:
    return sum(1 for m in _messages(report) if m.get("role") == "assistant")


def turn_values(report: dict[str, Any], name: str) -> list[float]:
    """Every turn's value of one of LATENCY_METRICS, in seconds, in conversation order."""
    role = LATENCY_METRICS[name]
    return [
        m["metrics"][name]
        for m in _messages(report)
        if m.get("role") == role and name in m.get("metrics", {})
    ]


def p50_max(values: list[float]) -> dict[str, float | None]:
    return {
        "p50": round(median(values), 3) if values else None,
        "max": round(max(values), 3) if values else None,
    }


def _messages(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item
        for item in report.get("chat_history", {}).get("items", [])
        if item.get("type") == "message"
    ]
