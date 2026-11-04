"""`soop latency`: the patient bot's reply latency, one row per call, from each report.json.

The iteration log in golden-docs/architecture.md quotes this table before and after each change
to the pipeline. A call's row is the `latency` block `artifacts.save_call` wrote into its
report.json: the median and worst time from the clinic agent going quiet to the patient's first
word (`e2e`), and the median of the stages inside it (end of turn, first LLM token, first TTS
audio). The last row pools every turn of the listed calls, so two sets of calls can be compared
on the same footing. Calls kept under a grouping directory such as recordings/early/ are
labelled with it ("early/02").

Pure: it takes report dicts, so the CLI does the reading.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from . import artifacts

# The table's columns, and which of them hold numbers (right-aligned).
COLUMNS = (
    "call",
    "scenario",
    "turns",
    "e2e p50",
    "e2e max",
    "eot p50",
    "llm p50",
    "tts p50",
    "length",
    "close",
)
_NUMERIC = frozenset({"turns", "e2e p50", "e2e max", "eot p50", "llm p50", "tts p50", "length"})


@dataclass(frozen=True)
class Row:
    """One call's latency, or the pooled turns of several. Seconds; None where nothing was
    measured (a call without patient replies)."""

    call: str  # "07", "early/02", or "all 12 calls" for the pooled row
    scenario: str
    turns: int
    e2e_p50: float | None
    e2e_max: float | None
    eot_p50: float | None
    llm_p50: float | None
    tts_p50: float | None
    duration_s: float | None = None
    close: str | None = None

    def cells(self) -> list[str]:
        length = artifacts.clock(self.duration_s) if self.duration_s is not None else "-"
        return [
            self.call,
            self.scenario,
            str(self.turns),
            *(
                _seconds(value)
                for value in (self.e2e_p50, self.e2e_max, self.eot_p50, self.llm_p50, self.tts_p50)
            ),
            length,
            self.close or "-",
        ]


def call_row(report: dict[str, Any], *, group: str | None = None) -> Row:
    """A call's row from its report.json; `group` is the directory it was moved into, if any."""
    call = report.get("call", {})
    latency = report.get("latency") or artifacts.latency_summary(report)
    call_id = str(call.get("id", "?"))
    return Row(
        call=f"{group}/{call_id}" if group else call_id,
        scenario=call.get("scenario") or "?",
        turns=latency.get("turns", 0),
        e2e_p50=latency["e2e_latency"]["p50"],
        e2e_max=latency["e2e_latency"]["max"],
        eot_p50=latency["end_of_turn_delay"]["p50"],
        llm_p50=latency["llm_node_ttft"]["p50"],
        tts_p50=latency["tts_node_ttfb"]["p50"],
        duration_s=call.get("duration_s"),
        close=call.get("close_reason"),
    )


def pooled_row(reports: Sequence[dict[str, Any]]) -> Row:
    """Every turn of `reports` taken together: the median of all their turns, not a median of
    the calls' medians, so a long call weighs more than a short one."""

    def pooled(name: str) -> dict[str, float | None]:
        return artifacts.p50_max([v for r in reports for v in artifacts.turn_values(r, name)])

    e2e = pooled("e2e_latency")
    return Row(
        call=f"all {len(reports)} call{'' if len(reports) == 1 else 's'}",
        scenario="",
        turns=sum(artifacts.patient_turns(r) for r in reports),
        e2e_p50=e2e["p50"],
        e2e_max=e2e["max"],
        eot_p50=pooled("end_of_turn_delay")["p50"],
        llm_p50=pooled("llm_node_ttft")["p50"],
        tts_p50=pooled("tts_node_ttfb")["p50"],
    )


def render_table(rows: Sequence[Row], pooled: Row | None = None) -> str:
    """A Markdown table, padded so it also reads in a terminal; the pooled row comes last."""
    body = [row.cells() for row in [*rows, *([pooled] if pooled else [])]]
    widths = [max(map(len, column)) for column in zip(COLUMNS, *body, strict=True)]
    rule = [
        "-" * (w - 1) + ":" if name in _NUMERIC else "-" * w
        for name, w in zip(COLUMNS, widths, strict=True)
    ]

    def line(cells: Sequence[str]) -> str:
        padded = [
            cell.rjust(w) if name in _NUMERIC else cell.ljust(w)
            for name, cell, w in zip(COLUMNS, cells, widths, strict=True)
        ]
        return "| " + " | ".join(padded) + " |"

    return "\n".join([line(COLUMNS), "| " + " | ".join(rule) + " |", *map(line, body)])


def _seconds(value: float | None) -> str:
    return f"{value:.2f}" if value is not None else "-"
