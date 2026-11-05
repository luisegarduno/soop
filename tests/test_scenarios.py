from dataclasses import replace
from pathlib import Path
from typing import get_args

import pytest
import yaml

from soop import scenarios
from soop.scenarios import BargeIn, Category, ScenarioError

VALID = {
    "label": "A test caller",
    "category": "faq",
    "goal": "Find out the office hours.",
    "expect": "States the hours.",
    "identity": "fictional",
    "voice": "Sarah",
    "persona": "PERSONA: You are Sam.\n\nOPENING LINE: Hi, what are your hours?",
}

# The ticket's "Call Scenarios to Test", and the categories that cover each item.
TICKET_LIST = {
    "simple appointment scheduling": {"scheduling"},
    "rescheduling or canceling": {"reschedule", "cancel"},
    "medication refill requests": {"refill"},
    "questions about office hours, locations, and insurance": {"faq"},
    "edge cases: interruptions, unclear requests, unusual scenarios": {"edge"},
}


def write(directory: Path, name: str, data: object) -> Path:
    path = directory / name
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


# --- The scenario set ---


def test_every_scenario_file_loads():
    found = scenarios.load_all()
    files = sorted(scenarios.SCENARIOS_DIR.glob("*.yaml"))
    assert len(found) >= 12
    assert [s.id for s in found] == [path.stem[3:] for path in files]
    assert len({s.id for s in found}) == len(found)


def test_scenarios_are_numbered_in_campaign_order_from_01():
    found = scenarios.load_all()
    assert [s.number for s in found] == list(range(1, len(found) + 1))


def test_categories_cover_the_tickets_list():
    categories = {s.category for s in scenarios.load_all()}
    assert categories == set(get_args(Category))
    for item, needed in TICKET_LIST.items():
        assert needed <= categories, item


def test_edge_cases_include_an_interruption_and_an_unclear_request():
    edge = {s.id: s for s in scenarios.load_all() if s.category == "edge"}
    assert any(s.barge_in for s in edge.values())
    assert "mumbled-request" in edge


def test_office_faq_asks_about_hours_locations_insurance_and_parking():
    faq = scenarios.load("office-faq")
    text = f"{faq.goal} {faq.persona}".lower()
    for topic in ("office hours", "offices are", "insurance", "park"):
        assert topic in text, topic


def test_existing_patient_flows_use_the_registered_identity():
    found = {s.id: s for s in scenarios.load_all()}
    for scenario_id in ("reschedule-existing", "cancel-then-reverse", "refill-routine"):
        assert found[scenario_id].identity == "registered"
    assert found["dob-mismatch"].identity == "registered"
    assert "{dob}" not in found["dob-mismatch"].persona  # the point is the wrong date


def test_only_the_barge_in_scenario_talks_over_the_agent():
    with_barge_in = [s for s in scenarios.load_all() if s.barge_in]
    assert [s.id for s in with_barge_in] == ["barge-in"]
    (scenario,) = with_barge_in
    assert scenario.barge_in.after_seconds == 1.5
    assert len(scenario.barge_in.lines) == 1  # it interrupts the agent once


def test_load_by_id():
    scenario = scenarios.load("refill-controlled-substance")
    assert scenario.number == 7
    assert scenario.category == "refill"
    assert scenario.identity == "registered"
    assert scenario.max_minutes == 5
    assert scenario.barge_in is None
    assert scenario.persona.startswith("PERSONA:")


# --- Selecting scenarios for a campaign ---


@pytest.fixture
def found():
    return scenarios.load_all()


def ids(selected):
    return [s.id for s in selected]


def test_select_everything_by_default(found):
    assert scenarios.select(found) == found


def test_select_only_by_number_or_id_keeps_campaign_order(found):
    selected = scenarios.select(found, only=["11", "office-faq", "2"])
    assert ids(selected) == ["schedule-sunday-10am", "office-faq", "barge-in"]


def test_select_from_a_scenario_on(found):
    assert [s.number for s in scenarios.select(found, start="10")] == list(range(10, 17))
    assert scenarios.select(found, start="barge-in")[0].id == "barge-in"


def test_select_only_and_from_combine(found):
    assert ids(scenarios.select(found, only=["02", "11"], start="05")) == ["barge-in"]


@pytest.mark.parametrize(("only", "start"), [(["99"], None), (["no-such-id"], None), ([], "13x")])
def test_select_names_an_unknown_scenario(found, only, start):
    with pytest.raises(ScenarioError, match="no scenario"):
        scenarios.select(found, only=only, start=start)


# --- Validation ---


def test_unknown_id_lists_the_known_ones():
    with pytest.raises(ScenarioError, match="refill-controlled-substance"):
        scenarios.load("no-such-scenario")


@pytest.mark.parametrize(
    "key", ["label", "category", "goal", "expect", "identity", "voice", "persona"]
)
def test_missing_key_names_file_and_key(tmp_path, key):
    write(tmp_path, "01-broken.yaml", {k: v for k, v in VALID.items() if k != key})
    with pytest.raises(ScenarioError) as raised:
        scenarios.load_all(tmp_path)
    assert "01-broken.yaml" in str(raised.value)
    assert repr(key) in str(raised.value)


@pytest.mark.parametrize(
    ("change", "key"),
    [
        ({"goal": "  "}, "goal"),
        ({"category": "billing"}, "category"),
        ({"identity": "real"}, "identity"),
        ({"max_minutes": 0}, "max_minutes"),
        ({"max_minutes": 6}, "max_minutes"),
        ({"max_minutes": "four"}, "max_minutes"),
        ({"max_minutes": True}, "max_minutes"),
        ({"max_minute": 3}, "max_minute"),  # a typo is an unknown key, not a silent default
        ({"persona": "PERSONA: You are {name}."}, "persona"),  # placeholder on a fictional caller
        ({"identity": "registered"}, "persona"),  # registered caller without {name}
    ],
)
def test_invalid_value_names_file_and_key(tmp_path, change, key):
    write(tmp_path, "02-broken.yaml", VALID | change)
    with pytest.raises(ScenarioError) as raised:
        scenarios.load_all(tmp_path)
    assert "02-broken.yaml" in str(raised.value)
    assert repr(key) in str(raised.value)


def test_file_must_be_a_mapping(tmp_path):
    write(tmp_path, "03-list.yaml", ["not", "a", "mapping"])
    with pytest.raises(ScenarioError, match="03-list.yaml"):
        scenarios.load_all(tmp_path)


def test_file_name_must_carry_a_number_and_an_id(tmp_path):
    write(tmp_path, "office-faq.yaml", VALID)
    with pytest.raises(ScenarioError, match="office-faq.yaml"):
        scenarios.load_all(tmp_path)


def test_ids_are_unique(tmp_path):
    write(tmp_path, "04-office-faq.yaml", VALID)
    write(tmp_path, "05-office-faq.yaml", VALID)
    with pytest.raises(ScenarioError, match="'office-faq'"):
        scenarios.load_all(tmp_path)


def test_numbers_are_unique(tmp_path):
    write(tmp_path, "04-office-faq.yaml", VALID)
    write(tmp_path, "04-office-hours.yaml", VALID)
    with pytest.raises(ScenarioError, match="number 04 is used by 04-office-faq.yaml"):
        scenarios.load_all(tmp_path)


def test_registered_persona_may_use_the_identity_placeholders(tmp_path):
    persona = "PERSONA: You are {name}.\n\nFACTS:\n- Date of birth: {dob}"
    write(tmp_path, "06-registered.yaml", VALID | {"identity": "registered", "persona": persona})
    (scenario,) = scenarios.load_all(tmp_path)
    assert scenario.id == "registered"
    assert scenario.number == 6
    assert scenario.max_minutes == 4


# --- barge_in ---

BARGE_IN = {"after_seconds": 1.5, "lines": ["  Sorry, can I jump in?  ", "One more thing."]}


def test_barge_in_loads(tmp_path):
    write(tmp_path, "11-barge-in.yaml", VALID | {"barge_in": BARGE_IN})
    (scenario,) = scenarios.load_all(tmp_path)
    assert scenario.barge_in == BargeIn(1.5, ("Sorry, can I jump in?", "One more thing."))


@pytest.mark.parametrize(
    ("barge_in", "key"),
    [
        ("now", "'barge_in'"),
        (["Sorry"], "'barge_in'"),
        ({"lines": ["Sorry"]}, "'barge_in.after_seconds'"),
        (BARGE_IN | {"after_seconds": 0.2}, "'barge_in.after_seconds'"),
        (BARGE_IN | {"after_seconds": 11}, "'barge_in.after_seconds'"),
        (BARGE_IN | {"after_seconds": "1.5"}, "'barge_in.after_seconds'"),
        (BARGE_IN | {"after_seconds": True}, "'barge_in.after_seconds'"),
        ({"after_seconds": 1.5}, "'barge_in.lines'"),
        (BARGE_IN | {"lines": []}, "'barge_in.lines'"),
        (BARGE_IN | {"lines": "Sorry"}, "'barge_in.lines'"),
        (BARGE_IN | {"lines": ["Sorry", " "]}, "'barge_in.lines'"),
        (BARGE_IN | {"lines": ["Sorry", 3]}, "'barge_in.lines'"),
        (BARGE_IN | {"line": ["Sorry"]}, "'barge_in.line'"),
        (BARGE_IN | {"lines": ["It's {name}!"]}, "'barge_in.lines'"),  # a fictional caller
    ],
)
def test_invalid_barge_in_names_file_and_key(tmp_path, barge_in, key):
    write(tmp_path, "11-broken.yaml", VALID | {"barge_in": barge_in})
    with pytest.raises(ScenarioError) as raised:
        scenarios.load_all(tmp_path)
    assert "11-broken.yaml" in str(raised.value)
    assert key in str(raised.value)


def test_optional_mechanics_default_to_off_and_english(tmp_path):
    write(tmp_path, "01-plain.yaml", VALID)
    (scenario,) = scenarios.load_all(tmp_path)
    assert scenario.language == "en"
    assert scenario.pause_before_reply_seconds is None
    assert scenario.barge_in is None


def test_language_and_pause_load(tmp_path):
    write(tmp_path, "14-spanish.yaml", VALID | {"language": "es", "pause_before_reply_seconds": 12})
    (scenario,) = scenarios.load_all(tmp_path)
    assert scenario.language == "es"
    assert scenario.pause_before_reply_seconds == 12.0


@pytest.mark.parametrize(
    ("change", "key"),
    [
        ({"language": "spanish"}, "'language'"),
        ({"language": "ES"}, "'language'"),
        ({"language": ["en", "es"]}, "'language'"),
        ({"pause_before_reply_seconds": 1}, "'pause_before_reply_seconds'"),
        ({"pause_before_reply_seconds": 20}, "'pause_before_reply_seconds'"),
        ({"pause_before_reply_seconds": "12"}, "'pause_before_reply_seconds'"),
        ({"pause_before_reply_seconds": True}, "'pause_before_reply_seconds'"),
        ({"pause_before_reply_seconds": None}, "'pause_before_reply_seconds'"),
    ],
)
def test_invalid_language_or_pause_names_file_and_key(tmp_path, change, key):
    write(tmp_path, "16-broken.yaml", VALID | change)
    with pytest.raises(ScenarioError) as raised:
        scenarios.load_all(tmp_path)
    assert "16-broken.yaml" in str(raised.value)
    assert key in str(raised.value)


# --- Voices ---

VOICES = {"Sarah": {"en"}, "Valeria": {"es"}, "Hazel": {"en"}}


def test_voices_the_account_has_in_the_callers_language_pass():
    found = [
        scenarios.load("new-patient-scheduling"),  # Hazel
        replace(scenarios.load("office-faq"), voice="Valeria", language="es"),
    ]
    assert scenarios.voice_problems(found, VOICES) == []


def test_a_voice_the_account_lacks_or_one_in_another_language_is_named():
    faq = scenarios.load("office-faq")
    problems = scenarios.voice_problems(
        [replace(faq, voice="Nobody"), replace(faq, voice="Sarah", language="es")], VOICES
    )
    assert problems == [
        "08-office-faq: the account has no voice 'Nobody'",
        "08-office-faq: voice 'Sarah' speaks en, not es",
    ]


def test_every_scenario_names_a_voice_and_the_spanish_caller_a_spanish_one():
    found = {s.id: s for s in scenarios.load_all()}
    assert found["spanish-switch"].language == "es"
    assert {s.language for s in found.values()} == {"en", "es"}


# --- Scenarios 13-16 ---


def test_the_long_silence_caller_pauses_and_no_one_else_does():
    paused = [s.id for s in scenarios.load_all() if s.pause_before_reply_seconds]
    assert paused == ["long-silence"]
    assert scenarios.load("long-silence").pause_before_reply_seconds >= 10  # a real dead-air gap


def test_the_later_scenarios_are_edge_cases_with_a_fictional_caller():
    for scenario_id in ("human-transfer", "spanish-switch", "medical-advice", "long-silence"):
        scenario = scenarios.load(scenario_id)
        assert scenario.category == "edge", scenario_id
        assert scenario.identity == "fictional", scenario_id
        assert scenario.max_minutes == 5, scenario_id


def test_registered_barge_in_lines_may_use_the_identity_placeholders(tmp_path):
    registered = {"identity": "registered", "persona": "PERSONA: You are {name}."}
    barge_in = {"after_seconds": 2, "lines": ["It's {name}, sorry!"]}
    write(tmp_path, "09-registered.yaml", VALID | registered | {"barge_in": barge_in})
    (scenario,) = scenarios.load_all(tmp_path)
    assert scenario.barge_in == BargeIn(2.0, ("It's {name}, sorry!",))
