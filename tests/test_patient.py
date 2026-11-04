"""The patient's call rules: it can hang up, and it never answers before the call is active."""

from types import SimpleNamespace

import pytest
from livekit.agents.beta import EndCallTool

from soop import scenarios
from soop.patient import PREAMBLE, PatientAgent, call_is_active


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    return PatientAgent(scenarios.load("refill-controlled-substance"))


def test_patient_can_end_the_call(agent):
    (tool,) = agent.tools
    assert isinstance(tool, EndCallTool)
    assert "end_call" in PREAMBLE
    assert "call end_call" in agent.instructions


@pytest.mark.parametrize(
    ("callee", "active"),
    [
        (None, False),  # not in the room yet
        (SimpleNamespace(attributes={}), False),
        (SimpleNamespace(attributes={"sip.callStatus": "dialing"}), False),  # ringback
        (SimpleNamespace(attributes={"sip.callStatus": "ringing"}), False),
        (SimpleNamespace(attributes={"sip.callStatus": "active"}), True),
        (SimpleNamespace(attributes={"sip.callStatus": "hangup"}), False),
    ],
)
def test_replies_wait_for_the_call_to_be_active(callee, active):
    assert call_is_active(callee) is active
