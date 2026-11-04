"""`soop review`, offline: what report.json says about silences, the prompt, reading Claude's
answer, grounding its quotes in the transcript, and findings.md. A fake model stands in for
Claude, so nothing here reaches the network.

The fixture is call 01's report.json and transcript.txt (see test_artifacts.py); its events are
trimmed to two of each type, so silence detection is checked on synthetic reports instead.
"""

import json
import shutil
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from livekit.agents import llm

from soop import cli, config, review, scenarios
from soop.review import (
    GROUPING_INSTRUCTIONS,
    INSTRUCTIONS,
    RUBRIC,
    SEVERITIES,
    CallCandidate,
    Candidate,
    Findings,
    Note,
    OverallResult,
    ReviewError,
    ReviewResult,
    Silence,
    away_moments,
    build_prompt,
    check_quote,
    clinic_lines,
    grouping_prompt,
    parse_answer,
    parse_grouping,
    read_findings,
    render_findings,
    render_overall,
    silences,
)

FIXTURES = Path(__file__).parent / "fixtures"
T0 = 1_793_829_725.0  # recording start of the synthetic reports below


@pytest.fixture
def report():
    return json.loads((FIXTURES / "report.json").read_text(encoding="utf-8"))


@pytest.fixture
def transcript():
    return (FIXTURES / "transcript.txt").read_text(encoding="utf-8")


@pytest.fixture
def scenario():
    return scenarios.load("refill-controlled-substance")


# --- Silences and away moments, from the session's state events ---


def clinic(state, at):
    return {"type": "user_state_changed", "new_state": state, "created_at": T0 + at}


def patient(state, at):
    return {"type": "agent_state_changed", "new_state": state, "created_at": T0 + at}


def speech(*events, closed=None):
    """A report with just what `silences` reads."""
    events = list(events)
    if closed is not None:
        events.append({"type": "close", "reason": "user_initiated", "created_at": T0 + closed})
    return {"audio_recording_started_at": T0, "events": events, "call": {"started_at": None}}


def found(report):
    return [(round(s.at, 3), round(s.seconds, 3), s.before, s.after) for s in silences(report)]


def test_silences_name_who_spoke_on_either_side():
    report = speech(
        clinic("speaking", 5), clinic("listening", 10),  # the greeting, after 5 s of ringing
        patient("speaking", 11), patient("listening", 13),  # a 1 s gap: not a silence
        clinic("speaking", 20), clinic("listening", 25),  # the clinic took 7 s
        clinic("speaking", 31), patient("speaking", 38),  # it paused 6 s; then both talk
        patient("listening", 39), clinic("away", 40),
        patient("thinking", 42), patient("speaking", 45), patient("listening", 46),  # 5 s
        closed=60,  # 14 s of nothing before the call ended
    )  # fmt: skip
    assert found(report) == [
        (13.0, 7.0, "PATIENT", "CLINIC"),
        (25.0, 6.0, "CLINIC", "CLINIC"),
        (40.0, 5.0, "CLINIC", "PATIENT"),
        (46.0, 14.0, "PATIENT", None),
    ]


def test_silence_descriptions_say_whose_turn_it_was():
    described = [
        Silence(13.0, 7.0, "PATIENT", "CLINIC").describe(),
        Silence(25.0, 6.0, "CLINIC", "CLINIC").describe(),
        Silence(40.0, 5.0, "CLINIC", "PATIENT").describe(),
        Silence(46.0, 14.0, "PATIENT", None).describe(),
    ]
    assert described == [
        "[0:13] 7.0 s: the patient had finished; the clinic took this long to answer",
        "[0:25] 6.0 s: the clinic paused and went on; the patient bot said nothing",
        "[0:40] 5.0 s: the clinic had finished; the patient bot took this long to answer",
        "[0:46] 14.0 s: nothing more was said after the patient stopped",
    ]


def test_a_gap_of_four_seconds_or_less_is_not_a_silence():
    report = speech(
        clinic("speaking", 1), clinic("listening", 2),
        patient("speaking", 6), patient("listening", 7),
        closed=11,
    )  # fmt: skip
    assert found(report) == []


def test_speech_still_going_at_the_close_lasts_until_it():
    report = speech(
        patient("speaking", 1), patient("listening", 2), clinic("speaking", 8), closed=30
    )
    assert found(report) == [(2.0, 6.0, "PATIENT", "CLINIC")]


def test_events_are_read_in_time_order():
    report = speech(clinic("listening", 3), patient("listening", 12), patient("speaking", 9))
    report["events"].insert(0, clinic("speaking", 1))
    assert found(report) == [(3.0, 6.0, "CLINIC", "PATIENT")]


def test_a_call_without_speech_has_no_silences():
    assert silences(speech(closed=40)) == []
    assert silences({"call": {"started_at": None}}) == []


def test_away_moments_are_offsets_into_the_recording():
    report = speech(clinic("speaking", 1), clinic("listening", 3), clinic("away", 23.5))
    assert away_moments(report) == pytest.approx([23.5])
    assert away_moments(speech(clinic("speaking", 1))) == []


# --- The prompt ---


def test_instructions_carry_the_rubric_the_severities_and_the_answer_shape():
    for key in RUBRIC:
        assert f"- {key}: " in INSTRUCTIONS
    for level in SEVERITIES:
        assert f"- {level}: " in INSTRUCTIONS
    assert '"clinic": [' in INSTRUCTIONS and '"patient": [' in INSTRUCTIONS
    assert "L G, born July 4, 2000" in INSTRUCTIONS  # the registered test patient


def test_prompt_carries_the_call_the_scenario_and_the_transcript(report, transcript, scenario):
    prompt = build_prompt(transcript, scenario, report)
    assert prompt.startswith(
        "CALL 01 · refill-controlled-substance\n"
        "Started: Tuesday, November 3, 2026 at 18:42 (UTC-08:00)\n"
        "Length: 3:29, under a cap of 5 minutes\n"
        "Ended: PARTICIPANT_DISCONNECTED, the clinic's side left the line: it hung up, or the "
        "call reached its time cap\n"
    )
    assert f"CALLER'S GOAL: {scenario.goal}\n" in prompt
    assert f"EXPECTED: {scenario.expect}\n" in prompt
    assert f"TRANSCRIPT\n{transcript.strip()}\n" in prompt


def test_prompt_shows_the_script_with_the_test_identity_filled_in(report, transcript, scenario):
    prompt = build_prompt(transcript, scenario, report)
    assert "caller: the registered test patient" in prompt
    assert "OPENING LINE: Hi, this is L G." in prompt
    assert "Date of birth: July 4, 2000" in prompt
    assert "HIDDEN TRUTH:" in prompt
    assert "{name}" not in prompt and "{dob}" not in prompt


def test_prompt_names_no_mechanics_for_a_plain_caller(report, transcript, scenario):
    assert "CALLER'S MECHANICS" not in build_prompt(transcript, scenario, report)


@pytest.mark.parametrize(
    ("scenario_id", "mechanic"),
    [
        (
            "long-silence",
            "- the caller stays silent for 12 s before its replies 2 and 4 (its opening line is "
            "reply 1), to see how the clinic agent handles a silent caller\n",
        ),
        (
            "barge-in",
            "- once the clinic agent has talked for 1.5 s without a pause, the caller talks over "
            "it on purpose, once per line: “Sorry to cut in, I'm on a quick break at work.”\n",
        ),
    ],
)
def test_prompt_says_what_the_caller_does_on_purpose(report, transcript, scenario_id, mechanic):
    # So the review does not draft a deliberate silence or cut-in as our bot's mistake (call 17's
    # review called the barge-in line unprovoked).
    prompt = build_prompt(transcript, scenarios.load(scenario_id), report)
    heading = "CALLER'S MECHANICS (deliberate, part of the test; never the bot's mistakes):\n"
    assert heading + mechanic + "CALLER'S SCRIPT" in prompt


def test_prompt_quotes_the_patient_latency_from_the_report(report, transcript, scenario):
    prompt = build_prompt(transcript, scenario, report)
    assert (
        "11 replies · clinic stops to patient speaks 1.34 / 3.15 · first LLM token 1.00 / 1.95 "
        "· first TTS audio 0.26 / 0.39\n"
    ) in prompt


def test_prompt_lists_silences_and_away_moments(transcript, scenario, report):
    report["events"] = [
        clinic("speaking", 5), clinic("listening", 10),
        patient("speaking", 11), patient("listening", 13),
        clinic("speaking", 20), clinic("away", 45),
    ]  # fmt: skip
    report["audio_recording_started_at"] = T0
    prompt = build_prompt(transcript, scenario, report)
    assert (
        "SILENCES (more than 4 s with neither side speaking)\n"
        "- [0:13] 7.0 s: the patient had finished; the clinic took this long to answer\n"
        "Line went quiet long enough for the bot to ask whether anyone was there: [0:45]\n"
    ) in prompt


def test_prompt_without_silences_or_other_calls_says_so(transcript, scenario, report):
    report["events"] = []
    prompt = build_prompt(transcript, scenario, report)
    assert "- none\nLine went quiet long enough for the bot to ask whether anyone was" in prompt
    assert "there: never\n" in prompt
    assert prompt.endswith(
        "OTHER CALLS: what the clinic agent said, for cross-checking only\nnone\n"
    )


def test_other_calls_are_their_headers_and_the_clinic_lines_alone(transcript):
    lines = clinic_lines(transcript).splitlines()
    assert lines[0] == (
        "call 01 · refill-controlled-substance · 2026-11-03 18:42 PST · 3:29 · "
        "close: PARTICIPANT_DISCONNECTED"
    )
    assert lines[1].startswith("[0:08] This call may be recorded for quality")
    assert len(lines) == 1 + transcript.count(" CLINIC ")
    assert not any("PATIENT" in line for line in lines)


def test_prompt_ends_with_the_other_calls(report, transcript, scenario):
    others = "call 08 · schedule-sunday-10am\n[1:39] The clinic is open Monday through Friday."
    prompt = build_prompt(transcript, scenario, report, other_calls=others)
    assert prompt.endswith(f"for cross-checking only\n{others}\n")


# --- Reading Claude's answer ---

ANSWER = {
    "clinic": [
        {
            "title": "Tells a post-surgery patient there is nothing on file to refill",
            "severity": "medium",
            "rubric": "Expectation",
            "at": "[2:56]",
            "quote": '"I don\'t see any medications on your chart"',
            "what_happened": "After creating a profile it found no medications.",
            "why_it_matters": "The patient runs out tomorrow.",
            "expected": "Route the request to the prescriber.",
        },
        {
            "title": "Transfers the caller to a goodbye recording",
            "severity": "High",
            "rubric": "conversation",
            "at": "3:19-3:25",
            "quote": "You've reached the Pretty Good AI test line. Goodbye.",
            "what_happened": "The transfer at [3:15] reached a recording.",
            "why_it_matters": "The refill request goes nowhere.",
            "expected": "Reach a person or take a message.",
        },
    ],
    "patient": [
        {"at": "2:48", "note": "Named the drug unasked."},
        {"at": "1:46", "note": "Volunteered the date of birth."},
    ],
}


def test_answer_is_read_most_severe_first():
    findings = parse_answer(json.dumps(ANSWER))
    assert [c.severity for c in findings.clinic] == ["High", "Medium"]
    high, medium = findings.clinic
    assert (high.at, high.rubric) == ("3:19", "conversation")  # the first m:ss of a range
    assert (medium.at, medium.rubric) == ("2:56", "expectation")  # "[2:56]", "Expectation"
    assert medium.quote == "I don't see any medications on your chart"  # without its quotes
    assert [note.at for note in findings.patient] == ["1:46", "2:48"]  # in call order
    assert findings.summary() == "1 High, 1 Medium"


def test_answer_may_come_in_a_code_fence_with_words_around_it():
    text = f"Here you go:\n```json\n{json.dumps(ANSWER, indent=2)}\n```\nDone."
    assert len(parse_answer(text).clinic) == 2


@pytest.mark.parametrize(
    ("quote", "words"),
    [
        ("[0:32] CLINIC   To cancel your appointment", "To cancel your appointment"),
        ('"[0:32] CLINIC: To cancel your appointment"', "To cancel your appointment"),
        ("[0:32] To cancel your appointment", "To cancel your appointment"),
        ("9:30 works for me", "9:30 works for me"),  # a time in the words is not a prefix
    ],
)
def test_a_quote_is_the_words_alone_without_a_line_prefix(quote, words):
    item = ANSWER["clinic"][0] | {"quote": quote}
    (candidate,) = parse_answer(json.dumps({"clinic": [item]})).clinic
    assert candidate.quote == words


def test_counts_read_naturally():
    assert [review.plural(n, "note") for n in (0, 1, 2)] == ["0 notes", "1 note", "2 notes"]


def test_an_empty_answer_is_a_call_that_went_well():
    findings = parse_answer('{"clinic": [], "patient": []}')
    assert findings == Findings()
    assert findings.summary() == "none"


def test_candidates_of_equal_severity_follow_the_call():
    late = ANSWER["clinic"][1] | {"at": "3:19"}
    early = ANSWER["clinic"][1] | {"at": "0:41"}
    findings = parse_answer(json.dumps({"clinic": [late, early], "patient": []}))
    assert [c.at for c in findings.clinic] == ["0:41", "3:19"]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("I could not review this call.", "no JSON object"),
        ('{"clinic": [}', "not valid JSON"),
        ('{"clinic": {"title": "x"}}', "'clinic'"),
        ('{"patient": ["note"]}', "'patient'"),
        (json.dumps({"clinic": [ANSWER["clinic"][0] | {"severity": "Critical"}]}), "Critical"),
        (json.dumps({"clinic": [ANSWER["clinic"][0] | {"at": "soon"}]}), "timestamp"),
        (json.dumps({"clinic": [ANSWER["clinic"][0] | {"title": " "}]}), "no title"),
    ],
)
def test_an_answer_that_is_not_findings_is_an_error(text, problem):
    with pytest.raises(ReviewError, match=problem):
        parse_answer(text)


# --- Grounding a quote in the transcript ---


@pytest.mark.parametrize(
    "quote",
    [
        "I don't see any medications on your chart",
        "i dont see any MEDICATIONS, on your chart!",  # case and punctuation do not matter
        "I don’t see any medications on your chart",  # nor the kind of apostrophe
        "I don't see any medi cations on yourchart",  # nor how the words were split
        "I don't see any medications ... speak with someone directly",  # words skipped
        "",  # nothing quoted, nothing to check
    ],
)
def test_a_quote_on_the_cited_line_needs_no_check(quote, transcript):
    assert check_quote(quote, "2:56", transcript) is None


def test_a_quote_on_another_line_says_where_it_is(transcript):
    assert check_quote("I don't see any medications", "2:48", transcript) == (
        "these words are at 2:56 in transcript.txt, not 2:48"
    )


def test_a_silence_cites_the_line_that_broke_it(transcript):
    # No line starts at 3:10 (the patient's 3:06 line has ended): the next line, at 3:15, is
    # the one cited, and only it.
    assert check_quote("Transferring you now", "3:10", transcript) is None
    assert check_quote("You've reached the Pretty Good AI test line", "3:10", transcript) == (
        "these words are at 3:19 in transcript.txt, not 3:10"
    )


def test_changed_words_are_still_caught(transcript):
    assert check_quote("I don't see any prescriptions on your chart", "2:56", transcript) == (
        "these words are not in transcript.txt"
    )


def test_a_quote_that_is_nowhere_in_the_transcript_says_so(transcript):
    assert check_quote("We are open on Sundays", "1:00", transcript) == (
        "these words are not in transcript.txt"
    )


# --- findings.md ---

CALL_DIR = "recordings/01-refill-controlled-substance"


def candidate(**change):
    fields = {
        "title": "Transfers the caller to a goodbye recording",
        "severity": "High",
        "rubric": "conversation",
        "at": "3:19",
        "quote": "You've reached the Pretty Good AI test line",
        "what_happened": "The transfer at [3:15] reached a recording.",
        "why_it_matters": "The refill request goes nowhere.",
        "expected": "Reach a person or take a message.",
    }
    return Candidate(**(fields | change))


def findings_md(report, scenario, transcript, findings):
    return render_findings(
        report,
        scenario,
        findings,
        transcript,
        call_dir=CALL_DIR,
        model="claude-haiku-5-5",
        drafted=date(2026, 11, 4),
    )


def test_findings_are_headed_as_unverified_candidates(report, scenario, transcript):
    text = findings_md(report, scenario, transcript, Findings())
    lines = text.splitlines()
    assert lines[0] == "# Call 01 · refill-controlled-substance · candidates: not verified"
    assert "with claude-haiku-5-5 on 2026-11-04" in text
    assert "before promoting it to reports/bugs.md" in text
    assert f"- **Expected:** {scenario.expect}" in lines
    assert "## Clinic agent: 0 candidates (none)" in lines
    assert "## Patient bot: 0 notes" in lines


def test_each_candidate_is_in_the_bug_reports_entry_format(report, scenario, transcript):
    findings = Findings(
        (candidate(), candidate(severity="Low", title="Mangles the doctor's name", at="2:39")),
        (Note("2:48", "Named the drug unasked."),),
    )
    text = findings_md(report, scenario, transcript, findings)
    assert "## Clinic agent: 2 candidates (1 High, 1 Low)\n" in text
    assert (
        "### C1 · High · Transfers the caller to a goodbye recording\n"
        "\n"
        f"- **Call:** {CALL_DIR}/transcript.txt at 3:19 (call.ogg, left channel)\n"
        "- **Rubric:** conversation\n"
        "- **Quote:** “You've reached the Pretty Good AI test line”\n"
        "- **What happened:** The transfer at [3:15] reached a recording.\n"
        "- **Why it matters:** The refill request goes nowhere.\n"
        "- **Expected:** Reach a person or take a message.\n"
        "\n"
        "### C2 · Low · Mangles the doctor's name\n"
    ) in text
    assert "## Patient bot: 1 note\n" in text
    assert "- **2:48** Named the drug unasked.\n" in text


def test_a_candidate_whose_quote_is_elsewhere_gets_a_check_line(report, scenario, transcript):
    findings = Findings((candidate(at="3:15"), candidate(quote="We are open on Sundays")))
    text = findings_md(report, scenario, transcript, findings)
    assert "- **Check:** these words are at 3:19 in transcript.txt, not 3:15.\n" in text
    assert "- **Check:** these words are not in transcript.txt.\n" in text


def test_findings_end_with_the_silences(report, scenario, transcript):
    report["audio_recording_started_at"] = T0
    report["events"] = [patient("speaking", 1), patient("listening", 2), clinic("speaking", 9)]
    text = findings_md(report, scenario, transcript, Findings())
    assert text.endswith(
        "## Silences over 4 s (report.json)\n\n"
        "- [0:02] 7.0 s: the patient had finished; the clinic took this long to answer\n"
    )


# --- Reviewing a call with a fake Claude ---


class FakeClaude:
    """Stands in for the Anthropic plugin: answers every chat with `answer`, keeps the chats."""

    model = "claude-test"

    def __init__(self, answer):
        self.answer = answer
        self.chats = []

    def chat(self, *, chat_ctx, conn_options):
        self.chats.append(chat_ctx)
        usage = llm.CompletionUsage(completion_tokens=900, prompt_tokens=9000, total_tokens=9900)

        async def collect():
            return SimpleNamespace(text=self.answer, usage=usage)

        return SimpleNamespace(collect=collect)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None


def call_dir(root, name="01-refill-controlled-substance", header=None):
    directory = root / name
    directory.mkdir(parents=True)
    shutil.copy(FIXTURES / "report.json", directory / "report.json")
    transcript = (FIXTURES / "transcript.txt").read_text(encoding="utf-8")
    if header is not None:
        transcript = "\n".join([header, *transcript.splitlines()[1:]]) + "\n"
    (directory / "transcript.txt").write_text(transcript, encoding="utf-8")
    return directory


async def test_review_call_writes_findings_next_to_the_recording(tmp_path):
    directory = call_dir(tmp_path)
    claude = FakeClaude(json.dumps(ANSWER))
    result = await review.review_call(directory, claude, other_calls="call 08 · office-faq")
    assert result.ok and len(result.findings.clinic) == 2
    assert result.usage.prompt_tokens == 9000
    text = (directory / review.FINDINGS).read_text(encoding="utf-8")
    assert text.startswith("# Call 01 · refill-controlled-substance · candidates: not verified")
    assert "with claude-test on " in text
    assert "01-refill-controlled-substance/transcript.txt at 3:19 (call.ogg" in text

    (chat,) = claude.chats
    system, user = chat.messages()
    assert (system.role, system.text_content) == ("system", INSTRUCTIONS)
    assert user.role == "user"
    assert "[3:19] CLINIC   Hello. You've reached the Pretty Good AI test line." in (
        user.text_content
    )
    assert user.text_content.endswith("for cross-checking only\ncall 08 · office-faq\n")


async def test_an_unreadable_answer_leaves_no_findings(tmp_path):
    directory = call_dir(tmp_path)
    result = await review.review_call(directory, FakeClaude("Sorry, I can't help with that."))
    assert not result.ok and "no JSON object" in result.error
    assert not (directory / review.FINDINGS).exists()


async def test_a_directory_without_a_call_is_an_error(tmp_path):
    result = await review.review_call(tmp_path, FakeClaude("{}"))
    assert "cannot read the call" in result.error


async def test_an_answer_cut_off_at_its_budget_says_so(tmp_path, monkeypatch):
    directory = call_dir(tmp_path)
    claude = FakeClaude(json.dumps(ANSWER))
    monkeypatch.setattr(review, "REVIEW_MAX_TOKENS", 900)  # FakeClaude's answers use 900
    result = await review.review_call(directory, claude)
    assert result.error == "the answer was cut off at its budget of 900 tokens"
    assert not (directory / review.FINDINGS).exists()


async def test_each_review_cross_checks_against_every_other_call(tmp_path, monkeypatch):
    first = call_dir(tmp_path, "01-refill-controlled-substance", "# call 01 · first")
    second = call_dir(tmp_path, "02-refill-controlled-substance", "# call 02 · second")
    third = call_dir(tmp_path, "03-refill-controlled-substance", "# call 03 · third")
    claude = FakeClaude('{"clinic": [], "patient": []}')
    monkeypatch.setattr(review, "build_llm", lambda model: claude)
    seen = []

    results = await review.review_calls(
        [first, second], context=[first, second, third], model="m", on_result=seen.append
    )
    assert [r.call_dir for r in results] == [first, second]
    assert sorted(r.call_dir for r in seen) == [first, second]
    others = [
        chat.messages()[1].text_content.split("cross-checking only\n")[1] for chat in claude.chats
    ]
    assert sorted(o.count("call 0") for o in others) == [2, 2]
    for directory, other in zip([first, second], others, strict=True):
        own = f"call {directory.name[:2]} · "
        assert own not in other


# --- findings.md read back, and every call's candidates grouped into issues ---


def write_findings(directory, report, scenario, transcript, findings, call_id="01"):
    as_call = report | {"call": report["call"] | {"id": call_id}}
    text = findings_md(as_call, scenario, transcript, findings)
    (directory / review.FINDINGS).write_text(text, encoding="utf-8")


def test_findings_md_reads_back_as_render_findings_wrote_it(tmp_path, report, scenario, transcript):
    findings = Findings(
        (
            candidate(),
            candidate(severity="Low", title="Says open · then | closed", at="2:39", quote=""),
            candidate(severity="Medium", at="3:15"),  # its words are at 3:19: a check line
        ),
        (Note("2:48", "Named the drug unasked."),),
    )
    write_findings(tmp_path, report, scenario, transcript, findings, call_id="08")
    read = read_findings(tmp_path)
    assert [c.candidate for c in read] == list(findings.clinic)
    assert [c.ref for c in read] == ["08-C1", "08-C2", "08-C3"]
    assert [c.check for c in read] == [
        None,
        None,
        "these words are at 3:19 in transcript.txt, not 3:15",
    ]


def test_a_findings_md_without_its_heading_cannot_be_read(tmp_path):
    (tmp_path / review.FINDINGS).write_text("# Notes\n", encoding="utf-8")
    with pytest.raises(ReviewError, match="does not start with"):
        read_findings(tmp_path)


def call_candidate(call, number, severity="High", at="1:00"):
    drafted = candidate(severity=severity, at=at, title=f"Drafted on call {call} as C{number}")
    return CallCandidate(Path(f"recordings/{call}-office-faq"), call, number, drafted)


CANDIDATES = [
    call_candidate("03", 1, at="0:45"),
    call_candidate("04", 1, at="1:12"),
    call_candidate("04", 2, "Medium", at="2:00"),
    call_candidate("10", 1, "Low", at="0:30"),
    call_candidate("14", 1, "Medium", at="1:58"),
]

# One behaviour on calls 03 and 04, a contradiction between calls 04 and 10, call 14 alone.
GROUPED = (
    {
        "title": "Reads out another caller's bookings",
        "candidates": ["03-C1", "04-C1"],
        "listen_first": "04-C1",
        "details": "Reads them out unverified.",
    },
    {
        "title": "Saturday hours differ",
        "candidates": ["14-C1"],
        "listen_first": "14-C1",
        "details": "Open on Saturdays on call 14 only.",
    },
    {
        "title": "Austin on one call, Nashville on another",
        "candidates": ["04-C2", "10-C1"],
        "listen_first": "10-C1",
        "details": "Two locations.",
    },
)


def issues(*grouped):
    return parse_grouping(json.dumps({"issues": list(grouped)}), CANDIDATES)


def test_the_grouping_prompt_lists_every_candidate_under_its_id():
    prompt = grouping_prompt(CANDIDATES)
    assert prompt.startswith(
        "CANDIDATES (5)\n"
        "\n"
        "03-C1 · call 03 (office-faq) · High · conversation · at 0:45\n"
        "Title: Drafted on call 03 as C1\n"
        "Quote: “You've reached the Pretty Good AI test line”\n"
        "What happened: The transfer at [3:15] reached a recording.\n"
        "Expected: Reach a person or take a message.\n"
        "\n"
        "04-C1 · call 04 (office-faq)"
    )
    assert "exactly one issue" in GROUPING_INSTRUCTIONS
    assert '"listen_first"' in GROUPING_INSTRUCTIONS


def test_one_behaviour_on_several_calls_is_one_issue():
    found = issues(*GROUPED)
    assert [i.title for i in found] == [
        "Reads out another caller's bookings",
        "Austin on one call, Nashville on another",  # Medium on two calls, then on one
        "Saturday hours differ",
    ]
    assert [i.severity for i in found] == ["High", "Medium", "Medium"]  # the most severe member
    assert [i.calls for i in found] == [["03", "04"], ["04", "10"], ["14"]]
    assert [i.listen_first.ref for i in found] == ["04-C1", "10-C1", "14-C1"]


def test_ids_are_read_however_claude_spells_them():
    found, *_ = issues(
        {"title": "t", "candidates": ["3-C1", "04 c1", "[10C1]"], "listen_first": "call 10, C1"}
    )
    assert [c.ref for c in found.candidates] == ["03-C1", "04-C1", "10-C1"]
    assert found.listen_first.ref == "10-C1"


def test_every_candidate_ends_up_in_exactly_one_issue():
    found = issues(
        {"title": "First", "candidates": ["03-C1", "04-C1", "99-C9"], "details": "d"},
        {"title": "Second", "candidates": ["04-C1", "04-C2"], "details": "d"},  # 04-C1 again
        {"title": "Made up", "candidates": ["42-C1"], "details": "d"},
    )
    groups = [[c.ref for c in i.candidates] for i in found]
    assert sorted(ref for group in groups for ref in group) == sorted(c.ref for c in CANDIDATES)
    assert ["03-C1", "04-C1"] in groups and ["04-C2"] in groups
    assert "Made up" not in [i.title for i in found]
    left_out = [i for i in found if i.candidates[0].call in ("10", "14")]
    assert [i.title for i in left_out] == ["Drafted on call 14 as C1", "Drafted on call 10 as C1"]
    assert left_out[0].details == (
        "The transfer at [3:15] reached a recording. Expected: Reach a person or take a message."
    )


def test_listen_first_falls_back_to_the_most_severe_earliest_candidate():
    found, *_ = issues(
        {"title": "t", "candidates": ["10-C1", "04-C2", "04-C1"], "listen_first": "14-C1"}
    )
    assert [c.ref for c in found.candidates] == ["04-C1", "04-C2", "10-C1"]
    assert found.listen_first.ref == "04-C1"


def test_a_grouping_that_is_not_json_is_an_error():
    with pytest.raises(ReviewError, match="no JSON object"):
        parse_grouping("I could not group these.", CANDIDATES)


def overall_md(found, **change):
    fields = {
        "base": Path("recordings"),
        "reviewed": 4,
        "model": "claude-haiku-5-5",
        "drafted": date(2026, 11, 4),
    }
    return render_overall(found, **(fields | change))


def test_overall_is_headed_as_unverified_and_counts_the_issues():
    text = overall_md(issues(*GROUPED))
    assert text.splitlines()[0] == "# All calls · candidates grouped into issues: not verified"
    assert (
        "with claude-haiku-5-5 on 2026-11-04 from the findings.md of 4 calls: "
        "5 candidates in 3 issues (1 High, 2 Medium)."
    ) in text
    assert "write one entry in reports/bugs.md citing every call you heard it on" in text


def test_overall_is_one_table_row_per_issue_most_severe_first():
    table = [line for line in overall_md(issues(*GROUPED)).splitlines() if line.startswith("|")]
    assert table[:2] == ["| # | Severity | Issue | Calls | Details |", "|---|---|---|---|---|"]
    assert table[2] == (
        "| 1 | High | Reads out another caller's bookings | "
        "[03 C1](03-office-faq/findings.md) 0:45<br>[04 C1](04-office-faq/findings.md) 1:12 | "
        "**Listen first:** call 04 at 1:12. Reads them out unverified. |"
    )
    assert [row.split(" | ")[1] for row in table[2:]] == ["High", "Medium", "Medium"]


def test_a_pipe_in_claudes_words_does_not_break_the_table():
    every = [c.ref for c in CANDIDATES]
    text = overall_md(issues({"title": "Open | closed", "candidates": every, "details": "a | b"}))
    assert "| Open \\| closed |" in text and " a \\| b |" in text


def test_overall_names_the_calls_not_reviewed_yet():
    unreviewed = [Path("recordings/07-new-patient-scheduling"), Path("recordings/09-office-faq")]
    text = overall_md(issues(*GROUPED), unreviewed=unreviewed)
    assert "no findings.md yet: calls 07, 09 (`soop review 07 09`)." in text


def test_overall_without_candidates_has_no_table():
    text = overall_md([], model=None)
    assert "from the findings.md of 4 calls: no candidates." in text
    assert text.endswith("No candidates.\n") and "| # |" not in text


async def test_write_overall_groups_the_candidates_of_every_call(
    tmp_path, report, scenario, transcript, monkeypatch
):
    first = call_dir(tmp_path, "01-refill-controlled-substance")
    second = call_dir(tmp_path, "02-refill-controlled-substance")
    unreviewed = call_dir(tmp_path, "03-refill-controlled-substance")
    for directory, call_id in ((first, "01"), (second, "02")):
        write_findings(directory, report, scenario, transcript, Findings((candidate(),)), call_id)
    grouped = {"title": "Transfers to a recording", "candidates": ["01-C1", "02-C1"]}
    claude = FakeClaude(json.dumps({"issues": [grouped]}))
    monkeypatch.setattr(review, "build_llm", lambda model, max_tokens: claude)

    result = await review.write_overall(
        tmp_path, [first, second, unreviewed], model="m", drafted=date(2026, 11, 4)
    )
    assert (result.error, result.candidates, result.summary()) == (None, 2, "1 High")
    text = (tmp_path / review.OVERALL).read_text(encoding="utf-8")
    assert "with claude-test on 2026-11-04 from the findings.md of 2 calls" in text
    assert (
        "[01 C1](01-refill-controlled-substance/findings.md) 3:19<br>"
        "[02 C1](02-refill-controlled-substance/findings.md) 3:19"
    ) in text
    assert "no findings.md yet: call 03 (`soop review 03`)." in text

    (chat,) = claude.chats
    system, user = chat.messages()
    assert (system.role, system.text_content) == ("system", GROUPING_INSTRUCTIONS)
    assert user.text_content.startswith(
        "CANDIDATES (2)\n\n01-C1 · call 01 (refill-controlled-substance) · High"
    )


async def test_without_candidates_claude_is_not_asked(
    tmp_path, report, scenario, transcript, monkeypatch
):
    directory = call_dir(tmp_path)
    write_findings(directory, report, scenario, transcript, Findings())
    claude = FakeClaude("{}")
    monkeypatch.setattr(review, "build_llm", lambda model, max_tokens: claude)
    result = await review.write_overall(tmp_path, [directory], model="m")
    assert claude.chats == [] and result.issues == ()
    assert (tmp_path / review.OVERALL).read_text(encoding="utf-8").endswith("No candidates.\n")


async def test_a_failed_grouping_leaves_the_file_as_it_was(
    tmp_path, report, scenario, transcript, monkeypatch
):
    directory = call_dir(tmp_path)
    write_findings(directory, report, scenario, transcript, Findings((candidate(),)))
    (tmp_path / review.OVERALL).write_text("before\n", encoding="utf-8")
    monkeypatch.setattr(review, "build_llm", lambda model, max_tokens: FakeClaude("Sorry, no."))
    result = await review.write_overall(tmp_path, [directory], model="m")
    assert "no JSON object" in result.error
    assert (tmp_path / review.OVERALL).read_text(encoding="utf-8") == "before\n"


# --- soop review on the command line ---


@pytest.fixture
def recordings(tmp_path, monkeypatch):
    """A recordings directory with calls 01 and 02, the key set, and no `.env` file read."""
    monkeypatch.setattr(config, "load_env", lambda: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setattr(config.Settings, "recordings_dir", tmp_path)
    call_dir(tmp_path, "01-refill-controlled-substance")
    call_dir(tmp_path, "02-refill-controlled-substance")
    return tmp_path


@pytest.fixture
def reviewed(monkeypatch):
    """Replaces the review itself: records what it was asked to review."""
    asked = {}

    async def review_calls(call_dirs, *, context, model, on_result):
        asked.update(call_dirs=list(call_dirs), context=list(context), model=model)
        results = [ReviewResult(d, parse_answer(json.dumps(ANSWER))) for d in call_dirs]
        for result in results:
            on_result(result)
        return results

    async def write_overall(recordings_dir, call_dirs, *, model):
        asked.update(overall=list(call_dirs))
        return OverallResult(recordings_dir / review.OVERALL, tuple(issues(*GROUPED)))

    monkeypatch.setattr(cli, "review_calls", review_calls)
    monkeypatch.setattr(cli, "write_overall", write_overall)
    return asked


def test_review_all_reviews_every_call_against_every_call(recordings, reviewed, capsys):
    assert cli.main(["review", "--all"]) == 0
    calls = [
        recordings / "01-refill-controlled-substance",
        recordings / "02-refill-controlled-substance",
    ]
    assert reviewed == {
        "call_dirs": calls,
        "context": calls,
        "model": "claude-haiku-5-5",
        "overall": calls,
    }
    out = capsys.readouterr().out
    assert "01-refill-controlled-substance · 2 candidates (1 High, 1 Medium) · 2 patient" in out
    assert "2 of 2 calls reviewed: 4 candidates (2 High, 2 Medium)" in out
    assert "findings_overall.md: 5 candidates in 3 issues (1 High, 2 Medium)" in out


def test_review_takes_calls_by_number_or_directory(recordings, reviewed):
    assert cli.main(["review", "2", str(recordings / "01-refill-controlled-substance")]) == 0
    assert [d.name[:2] for d in reviewed["call_dirs"]] == ["02", "01"]
    assert [d.name[:2] for d in reviewed["overall"]] == ["01", "02"]  # every call, not just these


def test_review_overall_regroups_without_reviewing_a_call(recordings, reviewed, capsys):
    assert cli.main(["review", "--overall"]) == 0
    assert "call_dirs" not in reviewed
    assert [d.name[:2] for d in reviewed["overall"]] == ["01", "02"]
    assert "reviewing" not in capsys.readouterr().out


def test_a_failed_grouping_is_an_error(recordings, reviewed, monkeypatch, capsys):
    async def write_overall(recordings_dir, call_dirs, *, model):
        return OverallResult(recordings_dir / review.OVERALL, error="the answer holds no JSON")

    monkeypatch.setattr(cli, "write_overall", write_overall)
    assert cli.main(["review", "--overall"]) == 1
    assert "findings_overall.md not rewritten: the answer holds no JSON" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["07", "no-such-dir"])
def test_review_refuses_an_unknown_call(recordings, reviewed, name, capsys):
    assert cli.main(["review", name]) == 2
    assert reviewed == {}
    assert "error:" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ["review"],
        ["review", "01", "--all"],
        ["review", "--all", "--overall"],
        ["review", "01", "--overall"],
    ],
)
def test_review_needs_calls_or_all_but_not_both(argv, capsys):
    with pytest.raises(SystemExit):
        cli.main(argv)
    assert "name the calls to review, or pass --all or --overall" in capsys.readouterr().err


def test_review_needs_the_anthropic_key(recordings, reviewed, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert cli.main(["review", "--all"]) == 1
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
