from pathlib import Path

import pytest
import yaml

from soop import scenarios
from soop.scenarios import ScenarioError

VALID = {
    "label": "A test caller",
    "category": "faq",
    "goal": "Find out the office hours.",
    "expect": "States the hours.",
    "identity": "fictional",
    "voice": "Sarah",
    "persona": "PERSONA: You are Sam.\n\nOPENING LINE: Hi, what are your hours?",
}


def write(directory: Path, name: str, data: object) -> Path:
    path = directory / name
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_every_scenario_file_loads():
    found = scenarios.load_all()
    assert found
    files = sorted(scenarios.SCENARIOS_DIR.glob("*.yaml"))
    assert [s.id for s in found] == [path.stem[3:] for path in files]


def test_load_by_id():
    scenario = scenarios.load("refill-controlled-substance")
    assert scenario.category == "refill"
    assert scenario.identity == "registered"
    assert scenario.max_minutes == 4
    assert scenario.persona.startswith("PERSONA:")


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


def test_registered_persona_may_use_the_identity_placeholders(tmp_path):
    persona = "PERSONA: You are {name}.\n\nFACTS:\n- Date of birth: {dob}"
    write(tmp_path, "06-registered.yaml", VALID | {"identity": "registered", "persona": persona})
    (scenario,) = scenarios.load_all(tmp_path)
    assert scenario.id == "registered"
    assert scenario.max_minutes == 4
