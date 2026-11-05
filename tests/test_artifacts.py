"""Transcript, latency and report assembly, checked against tests/fixtures/report.json.

The fixture is call 01's real report.json (refill-controlled-substance, 3:29, the clinic hung
up), trimmed to two events of each type; the chat history and every other key are as the call
left them. `fixtures/transcript.txt` is that call's transcript, whose offsets were checked
against the speech onsets on each channel of its call.ogg (all within a second).
"""

import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from soop import artifacts, scenarios
from soop.artifacts import (
    build_report,
    clock,
    latency_summary,
    read_call,
    render_transcript,
    write_call,
)
from soop.dialer import CallSpec

FIXTURES = Path(__file__).parent / "fixtures"
PACIFIC = ZoneInfo("America/Los_Angeles")
T0 = 1_793_829_725.0  # recording start of the synthetic reports below: 2026-11-04 14:02:05 PST


@pytest.fixture
def report():
    return json.loads((FIXTURES / "report.json").read_text(encoding="utf-8"))


@pytest.fixture
def lines(report):
    return render_transcript(report, tz=PACIFIC).splitlines()


def message(role, text, start=None, *, created=None, interrupted=False):
    item = {"type": "message", "role": role, "content": [text], "interrupted": interrupted}
    item["metrics"] = {"started_speaking_at": T0 + start} if start is not None else {}
    item["created_at"] = T0 + (created if created is not None else start or 0.0)
    return item


def tool_call(name, at):
    return {"type": "function_call", "name": name, "arguments": "{}", "created_at": T0 + at}


def synthetic(items, **call):
    """A report with just what render_transcript reads."""
    return {
        "audio_recording_started_at": T0,
        "chat_history": {"items": items},
        "call": {
            "id": "02",
            "scenario": "office-faq",
            "started_at": "2026-11-04T14:02:05-08:00",
            "duration_s": 90.0,
            "close_reason": "PARTICIPANT_DISCONNECTED",
            "audio": "call.ogg",
            "dial_error": None,
            **call,
        },
    }


def body(report):
    return render_transcript(report, tz=PACIFIC).splitlines()[3:]


# --- The transcript ---


def test_fixture_renders_to_the_expected_transcript(report):
    expected = (FIXTURES / "transcript.txt").read_text(encoding="utf-8")
    assert render_transcript(report, tz=PACIFIC) == expected


def test_header_names_call_scenario_start_duration_and_close(lines):
    assert lines[0] == (
        "# call 01 · refill-controlled-substance · 2026-11-03 18:42 PST · 3:29 · "
        "close: PARTICIPANT_DISCONNECTED"
    )
    assert lines[1] == (
        "# audio: call.ogg — left channel = clinic agent (callee), "
        "right channel = patient bot (caller)"
    )
    assert lines[2] == ""


def test_clinic_is_the_user_and_the_patient_is_the_assistant(lines):
    labels = [line.split()[1] for line in lines[3:]]
    # The clinic speaks twice in a row at 0:51 and 0:58 (a pause split its turn).
    assert labels == ["CLINIC", "PATIENT"] * 2 + ["CLINIC"] + ["CLINIC", "PATIENT"] * 9
    assert lines[3].startswith("[0:08] CLINIC   This call may be recorded for quality")
    assert lines[4].startswith("[0:26] PATIENT  No, I don't think so.")


def test_offsets_are_measured_from_the_start_of_the_recording(lines):
    offsets = [line[: line.index("]") + 1] for line in lines[3:]]
    assert offsets == [
        "[0:08]", "[0:26]", "[0:32]", "[0:41]", "[0:51]", "[0:58]", "[1:02]", "[1:12]",
        "[1:23]", "[1:32]", "[1:46]", "[1:59]", "[2:17]", "[2:28]", "[2:36]", "[2:39]",
        "[2:48]", "[2:56]", "[3:06]", "[3:15]", "[3:18]", "[3:19]", "[3:26]",
    ]  # fmt: skip


def test_interrupted_turn_is_marked(lines):
    assert lines[23] == "[3:18] PATIENT  Okay, thank you. I'll   [interrupted]"


def test_end_call_marks_the_goodbye_spoken_after_it(lines):
    # The clinic's goodbye recording, then end_call, then the patient's goodbye, cut off when
    # the clinic hung up.
    assert lines[-1] == "[3:26] PATIENT  Okay,   [interrupted] [end_call]"
    assert sum("[end_call]" in line for line in lines) == 1


def test_end_call_with_nothing_spoken_after_marks_the_last_patient_line():
    report = synthetic(
        [
            message("user", "Anything else?", 1.0),
            message("assistant", "No, thanks. Bye!", 3.0),
            tool_call("end_call", 4.0),
            {"type": "function_call_output", "name": "end_call", "output": "x", "is_error": False},
        ]
    )
    assert body(report)[-1] == "[0:03] PATIENT  No, thanks. Bye!   [end_call]"


def test_end_call_before_the_patient_spoke_gets_a_line_of_its_own():
    report = synthetic([message("user", "Hello?", 2.0), tool_call("end_call", 9.5)])
    assert body(report) == ["[0:02] CLINIC   Hello?", "[0:09] PATIENT  [end_call]"]


def test_offset_falls_back_to_created_at_and_never_goes_negative():
    report = synthetic(
        [
            message("user", "Hi there.", -2.0),  # speech started before the recording did
            message("assistant", "Hello.", None, created=75.4),  # no speaking metrics
        ]
    )
    assert body(report) == ["[0:00] CLINIC   Hi there.", "[1:15] PATIENT  Hello."]


def test_lines_follow_the_audio_timeline_and_skip_what_was_not_said():
    report = synthetic(
        [
            {"type": "agent_config_update", "instructions": "You are...", "created_at": T0},
            message("assistant", "Sorry, go on.", 12.0),
            message("user", "So the office\nopens at   eight.", 10.0),  # committed later
            message("user", "   ", 14.0),
            message("system", "hidden", 15.0),
        ]
    )
    assert body(report) == [
        "[0:10] CLINIC   So the office opens at eight.",
        "[0:12] PATIENT  Sorry, go on.",
    ]


def test_unanswered_call_header_carries_the_dial_error():
    report = synthetic([], audio=None, dial_error="call not answered: 480 Temporarily Unavailable")
    lines = render_transcript(report, tz=PACIFIC).splitlines()
    assert lines[1] == "# audio: none"
    assert lines[2] == "# dial: call not answered: 480 Temporarily Unavailable"
    assert lines[3:] == [""]


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [(0, "0:00"), (3.9, "0:03"), (61, "1:01"), (161.4, "2:41"), (600, "10:00")],
)
def test_clock(seconds, shown):
    assert clock(seconds) == shown


# --- Latency ---


def test_latency_summary_takes_median_and_max_per_metric(report):
    assert latency_summary(report) == {
        "turns": 11,
        "e2e_latency": {"p50": 1.343, "max": 3.145},
        "end_of_turn_delay": {"p50": 0.201, "max": 0.256},
        "llm_node_ttft": {"p50": 1.003, "max": 1.952},
        "tts_node_ttfb": {"p50": 0.263, "max": 0.389},
    }
    assert latency_summary(report) == report["latency"]


def test_latency_summary_of_a_call_with_no_turns():
    summary = latency_summary({"chat_history": {"items": []}})
    assert summary["turns"] == 0
    assert summary["e2e_latency"] == {"p50": None, "max": None}


# --- report.json ---


def framework_part(report):
    """The fixture as SessionReport.to_dict() returned it, before save_call added its keys."""
    return {k: v for k, v in report.items() if k not in ("call", "latency")}


@pytest.fixture
def pacific_local_time(monkeypatch):
    """call.started_at is written in the machine's zone; pin it to the fixture's."""
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_build_report_adds_call_and_latency_and_keeps_the_rest(report, pacific_local_time):
    raw = framework_part(report)
    built = build_report(
        raw,
        CallSpec("refill-controlled-substance", "01"),
        scenarios.load("refill-controlled-substance"),
        audio="call.ogg",
    )
    assert framework_part(built) == raw
    assert built["call"] == report["call"]
    assert built["latency"] == report["latency"]


def test_build_report_without_a_recording_start_counts_back_from_the_end(report):
    raw = framework_part(report) | {"audio_recording_started_at": None}
    built = build_report(
        raw,
        CallSpec("refill-controlled-substance", "01"),
        scenarios.load("refill-controlled-substance"),
        audio=None,
        dial_error="call not answered: 486 Busy Here",
    )
    started = datetime.fromisoformat(built["call"]["started_at"])
    assert started.timestamp() == pytest.approx(raw["timestamp"] - raw["duration_ms"] / 1000, abs=1)
    assert built["call"]["audio"] is None
    assert built["call"]["dial_error"] == "call not answered: 486 Busy Here"


def test_write_call_leaves_the_three_artifacts(report, tmp_path):
    audio = tmp_path / "audio.ogg"
    audio.write_bytes(b"OggS fake")
    out = tmp_path / "recordings" / "01-refill-controlled-substance"
    write_call(out, report, audio)
    assert sorted(p.name for p in out.iterdir()) == ["call.ogg", "report.json", "transcript.txt"]
    assert (out / artifacts.CALL_AUDIO).read_bytes() == b"OggS fake"
    assert json.loads((out / artifacts.REPORT).read_text(encoding="utf-8")) == report
    assert (out / artifacts.TRANSCRIPT).read_text(encoding="utf-8").startswith("# call 01 · ")


# --- Reading a call back (soop call, soop campaign) ---

CALL_01 = CallSpec("refill-controlled-substance", "01")


@pytest.fixture
def call_dir(report, tmp_path):
    audio = tmp_path / "audio.ogg"
    audio.write_bytes(b"OggS fake")
    out = tmp_path / "01-refill-controlled-substance"
    write_call(out, report, audio)
    return out


def test_read_call_of_a_complete_directory(call_dir):
    result = read_call(call_dir, CALL_01)
    assert result.ok
    assert (result.call, result.out_dir) == (CALL_01, call_dir)
    assert (result.duration_s, result.close_reason, result.turns) == (
        209.9,
        "PARTICIPANT_DISCONNECTED",
        11,
    )


def test_read_call_of_a_missing_directory_is_a_failure(tmp_path):
    result = read_call(tmp_path / "01-refill-controlled-substance", CALL_01)
    assert not result.ok
    assert "no report.json" in result.error


def test_read_call_of_an_unreadable_report_is_a_failure(call_dir):
    (call_dir / artifacts.REPORT).write_text("{not json", encoding="utf-8")
    assert "unreadable" in read_call(call_dir, CALL_01).error


def test_read_call_of_an_unanswered_call_is_a_failure(call_dir, report):
    report["call"]["dial_error"] = "call not answered: 486 Busy Here"
    (call_dir / artifacts.REPORT).write_text(json.dumps(report), encoding="utf-8")
    result = read_call(call_dir, CALL_01)
    assert result.error == "call not answered: 486 Busy Here"
    assert result.close_reason == "PARTICIPANT_DISCONNECTED"  # what is known is still read


@pytest.mark.parametrize("audio", ["missing", "empty", "not in the report"])
def test_read_call_without_audio_is_a_failure(call_dir, report, audio):
    if audio == "missing":
        (call_dir / artifacts.CALL_AUDIO).unlink()
    elif audio == "empty":
        (call_dir / artifacts.CALL_AUDIO).write_bytes(b"")
    else:
        report["call"]["audio"] = None
        (call_dir / artifacts.REPORT).write_text(json.dumps(report), encoding="utf-8")
    assert "no audio" in read_call(call_dir, CALL_01).error
