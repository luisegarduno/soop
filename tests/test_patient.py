"""The patient's call rules and mechanics: the persona it is given, hanging up, never answering
before the call is active, the idle nudge and the barge-in (driven through a fake session)."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from livekit.agents import NOT_GIVEN, AgentSession
from livekit.agents.beta import EndCallTool
from livekit.agents.llm import StopResponse

from soop import scenarios
from soop.config import Identity
from soop.patient import (
    DEAD_LINE_INSTRUCTIONS,
    NUDGE_LINE,
    PAUSED_REPLIES,
    PREAMBLE,
    CallMechanics,
    IdleNudge,
    PatientAgent,
    ReplyPause,
    barge_in_lines,
    call_is_active,
    render_instructions,
)
from soop.scenarios import BargeIn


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


# --- The persona ---


def test_registered_persona_gets_the_test_identity():
    text = render_instructions(scenarios.load("refill-controlled-substance"))
    assert "OPENING LINE: Hi, this is L G." in text
    assert "Date of birth: July 4, 2000" in text
    assert "{name}" not in text and "{dob}" not in text


def test_the_test_identity_is_filled_in_from_one_place():
    text = render_instructions(
        scenarios.load("reschedule-existing"), Identity("Ana B", "1990-01-31")
    )
    assert "Hi, this is Ana B." in text
    assert "Date of birth: January 31, 1990" in text


def test_fictional_persona_follows_preamble_and_goal_verbatim():
    scenario = scenarios.load("new-patient-scheduling")
    assert render_instructions(scenario) == (
        f"{PREAMBLE}\n\nYOUR GOAL ON THIS CALL: {scenario.goal}\n\n{scenario.persona}"
    )


def test_preamble_disowns_bookings_the_persona_never_made_and_keeps_holds_short():
    # Calls 05, 06, 16 and 17 accepted another caller's booking as the patient's own; calls 01,
    # 05, 06 and 15 offered a date of birth nobody had asked for; calls 08 and 17 answered "one
    # moment" with a sentence the clinic then talked over.
    assert "it is not yours: say so plainly, do not accept it or act on it" in PREAMBLE
    # Call 23 spoke its own reading of a garbled line aloud before answering.
    assert "Write only the words you say into the phone." in PREAMBLE
    assert 'set "for demo purposes" is part of their demo setup: let it go' in PREAMBLE
    assert "say one moment, just say okay, nothing more, and wait" in PREAMBLE


# --- A fake session: just what CallMechanics uses of AgentSession ---


class FakeHandle:
    def __init__(self):
        self.callbacks = []

    def add_done_callback(self, callback):
        self.callbacks.append(callback)

    def finish(self):
        for callback in self.callbacks:
            callback(self)


class FakeSession:
    def __init__(self):
        self.handlers = {}
        self.call_active = True
        self.user_state = "listening"
        self.agent_state = "listening"
        self.messages = []
        self.history = SimpleNamespace(messages=lambda: self.messages)
        self.said = []  # (text, allow_interruptions)
        self.replies = []  # generate_reply instructions
        self.handles = []
        self.away_timer_resets = 0
        self.shut_down = False
        self.interrupts = 0  # how many times pending speech was dropped
        self.uninterruptible_queued = False  # interrupt() raises, as the framework's does

    def on(self, event, callback):
        self.handlers.setdefault(event, []).append(callback)

    def off(self, event, callback):
        self.handlers[event].remove(callback)

    def clinic(self, state):
        """The session's view of the clinic agent changes: speaking, listening or away."""
        self.user_state = state
        for callback in list(self.handlers.get("user_state_changed", [])):
            callback(SimpleNamespace(old_state=None, new_state=state))

    def patient_has_spoken(self):
        self.messages.append(SimpleNamespace(role="assistant"))

    def say(self, text, *, allow_interruptions=NOT_GIVEN):
        self.said.append((text, allow_interruptions))
        return self._handle()

    def generate_reply(self, *, instructions):
        self.replies.append(instructions)
        return self._handle()

    def interrupt(self):
        if self.uninterruptible_queued:
            raise RuntimeError("speech does not allow interruptions")
        self.interrupts += 1

    def reset_away_timer(self):
        self.away_timer_resets += 1

    def shutdown(self):
        self.shut_down = True

    def _handle(self):
        self.handles.append(FakeHandle())
        return self.handles[-1]


@pytest.fixture
def session():
    return FakeSession()


async def test_mechanics_run_while_the_patient_is_the_active_agent(agent):
    async with AgentSession() as real:  # text mode: no models, no room
        await real.start(agent)
        for _ in range(50):  # on_enter runs as a task of its own
            if agent._mechanics is not None:
                break
            await asyncio.sleep(0.01)
        assert isinstance(agent._mechanics, CallMechanics)
        assert agent._call_active() is False  # no room, so the mechanics stay quiet
    assert agent._mechanics is None  # on_exit detached them when the session closed


def start(session, scenario_id="new-patient-scheduling", *, barge_in_after=None):
    scenario = scenarios.load(scenario_id)
    if barge_in_after is not None:
        scenario = replace(
            scenario, barge_in=replace(scenario.barge_in, after_seconds=barge_in_after)
        )
    mechanics = CallMechanics(session, scenario, call_active=lambda: session.call_active)
    mechanics.attach()
    return mechanics


# --- The idle nudge ---


def test_nudge_decision_asks_first_and_hangs_up_second():
    idle = IdleNudge()
    assert idle.on_away() == "nudge"
    assert idle.on_away() == "hang_up"
    idle.on_clinic_speaking()  # the clinic agent came back: a later silence starts over
    assert idle.on_away() == "nudge"


def test_first_away_asks_whether_anyone_is_there(session):
    start(session)
    session.clinic("away")
    assert session.said == [(NUDGE_LINE, NOT_GIVEN)]
    assert session.replies == []
    assert session.away_timer_resets == 0
    session.handles[0].finish()  # once asked, the countdown restarts so a second away can come
    assert session.away_timer_resets == 1


def test_second_away_in_a_row_ends_the_call(session):
    start(session)
    session.clinic("away")
    session.handles[0].finish()
    session.clinic("listening")  # reset_away_timer's away → listening
    session.clinic("away")
    assert session.said == [(NUDGE_LINE, NOT_GIVEN)]
    assert session.replies == [DEAD_LINE_INSTRUCTIONS]  # the model is asked to call end_call
    assert not session.shut_down
    session.handles[1].finish()  # whether or not it did, the call ends after the reply
    assert session.shut_down


def test_clinic_speaking_again_gives_a_later_silence_its_own_nudge(session):
    start(session)
    session.clinic("away")
    session.clinic("speaking")
    session.clinic("listening")
    session.clinic("away")
    assert session.said == [(NUDGE_LINE, NOT_GIVEN), (NUDGE_LINE, NOT_GIVEN)]
    assert session.replies == []


def test_clinic_speaking_up_during_the_goodbye_keeps_the_call(session):
    start(session)
    session.clinic("away")
    session.clinic("away")
    session.clinic("speaking")
    session.handles[1].finish()
    assert not session.shut_down


def test_nothing_is_said_into_the_ringback(session):
    session.call_active = False
    start(session)
    session.clinic("away")
    session.clinic("away")
    assert session.said == [] and session.replies == []


def test_detached_mechanics_do_nothing(session):
    start(session).detach()
    session.clinic("away")
    assert session.said == []


# --- The barge-in ---


def test_barge_in_lines_are_the_scenarios_in_order():
    assert barge_in_lines(scenarios.load("barge-in")) == [
        "Sorry to cut in, I'm on a quick break at work."
    ]
    assert barge_in_lines(scenarios.load("new-patient-scheduling")) == []


def test_barge_in_lines_get_the_test_identity():
    scenario = replace(
        scenarios.load("refill-controlled-substance"),
        barge_in=BargeIn(1.5, ("Sorry, it's {name}.", "Born {dob}.")),
    )
    assert barge_in_lines(scenario, Identity("Ana B", "1990-01-31")) == [
        "Sorry, it's Ana B.",
        "Born January 31, 1990.",
    ]


async def test_barge_in_talks_over_the_clinic_agent_once(session):
    start(session, "barge-in", barge_in_after=0.01)
    session.patient_has_spoken()
    session.clinic("speaking")
    assert session.said == []  # not straight away: after after_seconds of clinic speech
    await asyncio.sleep(0.05)
    line = "Sorry to cut in, I'm on a quick break at work."
    assert session.said == [(line, False)]  # uninterruptible, so it plays over the clinic
    session.clinic("listening")
    session.clinic("speaking")
    await asyncio.sleep(0.05)
    assert session.said == [(line, False)]  # one line, one barge-in


async def test_barge_in_drops_the_drafted_reply_so_the_line_plays_at_once(session):
    start(session, "barge-in", barge_in_after=0.01)
    session.patient_has_spoken()
    session.clinic("speaking")
    await asyncio.sleep(0.05)
    assert session.interrupts == 1
    assert len(session.said) == 1


async def test_no_barge_in_behind_an_uninterruptible_speech(session):
    start(session, "barge-in", barge_in_after=0.01)
    session.patient_has_spoken()
    session.uninterruptible_queued = True
    session.clinic("speaking")
    await asyncio.sleep(0.05)
    assert session.said == []


async def test_barge_in_never_cuts_into_the_greeting(session):
    start(session, "barge-in", barge_in_after=0.01)
    session.clinic("speaking")  # the patient has not said a word yet
    await asyncio.sleep(0.05)
    assert session.said == []


async def test_barge_in_waits_for_an_unbroken_stretch_of_clinic_speech(session):
    start(session, "barge-in", barge_in_after=0.03)
    session.patient_has_spoken()
    session.clinic("speaking")
    session.clinic("listening")  # paused before after_seconds
    await asyncio.sleep(0.06)
    assert session.said == []
    session.clinic("speaking")
    await asyncio.sleep(0.06)
    assert len(session.said) == 1


async def test_barge_in_holds_off_while_the_patient_is_replying(session):
    start(session, "barge-in", barge_in_after=0.01)
    session.patient_has_spoken()
    session.clinic("speaking")
    session.agent_state = "speaking"
    await asyncio.sleep(0.05)
    assert session.said == []


async def test_no_barge_in_before_the_call_is_answered_or_without_the_key(session):
    session.call_active = False
    start(session, "barge-in", barge_in_after=0.01)
    other = FakeSession()
    start(other, "new-patient-scheduling")
    for fake in (session, other):
        fake.patient_has_spoken()
        fake.clinic("speaking")
    await asyncio.sleep(0.05)
    assert session.said == [] and other.said == []


# --- The pause before a reply ---


def test_reply_pause_waits_before_replies_2_and_4_once_each():
    pause = ReplyPause(12.0)
    assert {2, 4} == PAUSED_REPLIES
    assert [pause.before_reply(n) for n in (1, 2, 2, 3, 4, 4, 5, 6)] == [
        0.0, 12.0, 0.0, 0.0, 12.0, 0.0, 0.0, 0.0,
    ]  # fmt: skip


def test_no_pause_without_the_key():
    pause = ReplyPause(None)
    assert [pause.before_reply(n) for n in range(1, 7)] == [0.0] * 6


@pytest.fixture
def sleeps(monkeypatch):
    """The seconds the mechanics slept for, without sleeping."""
    slept = []

    async def sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr("soop.patient.asyncio.sleep", sleep)
    return slept


async def test_long_silence_caller_goes_quiet_after_its_opening_line(session, sleeps):
    mechanics = start(session, "long-silence")
    await mechanics.pause_before_reply()  # reply 1, the opening line
    assert sleeps == []
    session.patient_has_spoken()
    await mechanics.pause_before_reply()  # reply 2
    assert sleeps == [12.0]


async def test_a_check_in_during_the_silence_is_answered_at_once(session, sleeps):
    mechanics = start(session, "long-silence")
    session.patient_has_spoken()
    await mechanics.pause_before_reply()  # reply 2 waits...
    await mechanics.pause_before_reply()  # ..."are you still there?" is reply 2 again: no wait
    assert sleeps == [12.0]
    session.patient_has_spoken()
    session.patient_has_spoken()
    await mechanics.pause_before_reply()  # reply 4
    session.patient_has_spoken()
    await mechanics.pause_before_reply()  # reply 5
    assert sleeps == [12.0, 12.0]


async def test_other_callers_never_pause(session, sleeps):
    mechanics = start(session, "new-patient-scheduling")
    for _ in range(5):
        session.patient_has_spoken()
        await mechanics.pause_before_reply()
    assert sleeps == []


@pytest.fixture
def on_a_call(monkeypatch, session):
    """A PatientAgent for the long-silence caller, attached to the fake session's call."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    callee = SimpleNamespace(attributes={"sip.callStatus": "active"})
    session.room_io = SimpleNamespace(linked_participant=callee)
    monkeypatch.setattr(PatientAgent, "session", property(lambda self: session))
    patient = PatientAgent(scenarios.load("long-silence"))
    patient._mechanics = start(session, "long-silence")
    return patient, callee


async def test_the_agent_pauses_before_replying_on_an_answered_call(on_a_call, session, sleeps):
    patient, _ = on_a_call
    session.patient_has_spoken()
    await patient.on_user_turn_completed(None, None)
    assert sleeps == [12.0]


async def test_speech_before_the_answer_gets_no_reply_and_no_pause(on_a_call, session, sleeps):
    patient, callee = on_a_call
    callee.attributes["sip.callStatus"] = "ringing"
    session.patient_has_spoken()
    with pytest.raises(StopResponse):
        await patient.on_user_turn_completed(None, None)
    assert sleeps == []
