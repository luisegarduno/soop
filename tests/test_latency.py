"""`soop latency`: one row per call and every turn pooled, over two fixture reports.

`fixtures/report.json` is call 01 (refill-controlled-substance, 3:29, 11 replies, the clinic hung
up) and `fixtures/report-13.json` is call 13 (the same scenario, 1:28, 7 replies, the patient
hung up), both real reports trimmed to two events of each type.
"""

import json
import shutil
from pathlib import Path

import pytest

from soop import cli, latency
from soop.latency import Row, call_row, pooled_row, render_table

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def call_01():
    return load("report.json")


@pytest.fixture
def call_13():
    return load("report-13.json")


# --- One row per call ---


def test_a_calls_row_is_its_latency_block(call_01):
    assert call_row(call_01) == Row(
        call="01",
        scenario="refill-controlled-substance",
        turns=11,
        e2e_p50=1.343,
        e2e_max=3.145,
        eot_p50=0.201,
        llm_p50=1.003,
        tts_p50=0.263,
        duration_s=209.9,
        close="PARTICIPANT_DISCONNECTED",
    )


def test_a_call_moved_into_a_group_is_labelled_with_it(call_13):
    row = call_row(call_13, group="early")
    assert row.call == "early/13"
    assert (row.turns, row.e2e_p50, row.close) == (7, 0.7, "USER_INITIATED")


def test_a_report_without_a_latency_block_is_measured_from_its_turns(call_01):
    without = {k: v for k, v in call_01.items() if k != "latency"}
    assert call_row(without) == call_row(call_01)


def test_a_call_without_replies_shows_dashes(call_01):
    silent = call_01 | {"chat_history": {"items": []}, "latency": None}
    cells = call_row(silent).cells()
    assert cells[2:8] == ["0", "-", "-", "-", "-", "-"]
    assert cells[8:] == ["3:29", "PARTICIPANT_DISCONNECTED"]


# --- Every turn pooled ---


def test_pooled_row_takes_the_median_of_every_turn_not_of_the_medians(call_01, call_13):
    row = pooled_row([call_01, call_13])
    assert row == Row(
        call="all 2 calls",
        scenario="",
        turns=18,
        e2e_p50=1.261,  # the medians of the two calls are 1.343 and 0.7
        e2e_max=3.145,
        eot_p50=0.201,
        llm_p50=0.946,
        tts_p50=0.216,
    )


def test_one_call_pooled_is_that_call(call_13):
    row = pooled_row([call_13])
    assert row.call == "all 1 call"
    assert (row.turns, row.e2e_p50, row.e2e_max, row.llm_p50) == (7, 0.7, 1.088, 0.696)


# --- The table ---


def test_table_is_markdown_with_numbers_right_aligned(call_01, call_13):
    lines = render_table(
        [call_row(call_01), call_row(call_13, group="early")], pooled_row([call_01, call_13])
    ).splitlines()
    assert [cell.strip() for cell in lines[0].strip("|").split("|")] == list(latency.COLUMNS)
    rule = [cell.strip() for cell in lines[1].strip("|").split("|")]
    assert rule[0].endswith("-") and rule[2].endswith(":") and rule[-1].endswith("-")
    assert lines[2].startswith("| 01 ")
    assert lines[3].startswith("| early/13 ")
    assert "|    0.70 |" in lines[3]
    assert lines[4].startswith("| all 2 calls ")
    assert len({len(line) for line in lines}) == 1  # padded: every line the same width


def test_table_without_a_pooled_row(call_01):
    assert len(render_table([call_row(call_01)]).splitlines()) == 3


# --- soop latency ---


@pytest.fixture
def recordings(tmp_path, monkeypatch):
    """A project with call 01 at the top and call 13 under recordings/early/."""
    monkeypatch.chdir(tmp_path)
    for name, directory in (
        ("report.json", "recordings/01-refill-controlled-substance"),
        ("report-13.json", "recordings/early/13-refill-controlled-substance"),
    ):
        (tmp_path / directory).mkdir(parents=True)
        shutil.copyfile(FIXTURES / name, tmp_path / directory / "report.json")
    return tmp_path / "recordings"


def table_rows(out):
    return [line.split("|")[1].strip() for line in out.splitlines() if line.startswith("| ")][2:]


def test_soop_latency_prints_one_row_per_call_directory_then_the_pool(recordings, capsys):
    assert cli.main(["latency"]) == 0
    assert table_rows(capsys.readouterr().out) == ["01", "early/13", "all 2 calls"]


def test_soop_latency_takes_numbers_and_ranges(recordings, capsys):
    assert cli.main(["latency", "13"]) == 0
    assert table_rows(capsys.readouterr().out) == ["early/13", "all 1 call"]
    assert cli.main(["latency", "01-12"]) == 0
    assert table_rows(capsys.readouterr().out) == ["01", "all 1 call"]


def test_soop_latency_names_an_unknown_call(recordings, capsys):
    assert cli.main(["latency", "20-30"]) == 2
    assert "no call numbered 20-30" in capsys.readouterr().err


def test_soop_latency_leaves_out_an_unreadable_report_and_says_so(recordings, capsys):
    (recordings / "01-refill-controlled-substance" / "report.json").write_text("{not json")
    assert cli.main(["latency"]) == 1
    captured = capsys.readouterr()
    assert table_rows(captured.out) == ["early/13", "all 1 call"]
    assert "01-refill-controlled-substance left out" in captured.err
