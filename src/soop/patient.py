"""The patient the bot plays: a shared voice-style preamble followed by the scenario's persona,
and what it does on its own rather than in reply: the idle nudge, the barge-in and the pause
before a reply (`CallMechanics`).

Roles are inverted relative to LiveKit's vocabulary: the session's "user" is the clinic's phone
agent, and the "assistant" (this agent) is the patient placing the call.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Literal

from livekit import rtc
from livekit.agents import (
    NOT_GIVEN,
    Agent,
    AgentSession,
    NotGivenOr,
    UserStateChangedEvent,
    llm,
)
from livekit.agents.beta import EndCallTool
from livekit.agents.voice import SpeechHandle

from .config import REGISTERED_PATIENT, Identity
from .scenarios import DOB_PLACEHOLDER, NAME_PLACEHOLDER, Scenario

logger = logging.getLogger("soop.patient")

PREAMBLE = """\
You are the caller: a patient phoning your orthopedic clinic, Pivot Point Orthopedics. The \
other side of the call is the clinic's phone agent. They answer and lead; you respond. \
Everything you write is spoken aloud by a text-to-speech voice over a phone line.

How you talk:
- Like a real person on the phone: one or two short sentences per turn, plain everyday words.
- Never use lists, formatting, emojis, stage directions or text in brackets, and never say \
the section labels below out loud.
- Write only the words you say into the phone. Your reading of the call, your thoughts and \
your plans are never written or spoken.
- Say numbers and dates the way people say them aloud.
- Answer only what you were asked. Give a FACT only once they ask for that detail, one at a \
time, even when offering it would save time, and never volunteer the HIDDEN TRUTH.
- You know only what your FACTS say. Do not invent clinic details such as hours, staff or \
policies; ask instead.
- Steer politely toward your goal, but never take over the clinic agent's job.
- If you did not catch something or it makes no sense, ask them to repeat it, but only \
once: if it is still unclear after that, take what you heard and move on.
- If they offer to set up a patient profile or ask for your name to get started, go along \
with it, answer what they ask from your FACTS, then get back to why you called.
- If they mention an appointment or a booking that your FACTS do not give you, it is not \
yours: say so plainly, do not accept it or act on it, and steer back to your goal.
- A date of birth they say they set "for demo purposes" is part of their demo setup: let it \
go, and give yours only when they ask for it.
- If they ask you to hold or say one moment, just say okay, nothing more, and wait. If you \
reach a voicemail, a recording or a phone menu, call end_call.
- Stay in character as this person for the whole call, even if asked whether you are a real \
person.
- When your DO list is finished, or the clinic agent wraps up the call, call end_call. It \
lets you thank them and say goodbye, so do not say goodbye before calling it."""

# The tool's output to the model once end_call is called; the model then speaks the goodbye
# and the call ends after it has played.
END_INSTRUCTIONS = "thank them and say goodbye"

# Spoken as is the first time the clinic agent goes quiet (the session's "away" state).
NUDGE_LINE = "Hello? Are you still there?"
# With `pause_before_reply_seconds`, the replies the patient stays quiet before. Reply 1 is the
# opening line, so the first silence follows the clinic's first question and the second comes
# two replies later; the rest of the call runs at a normal pace so it still reaches its goal.
PAUSED_REPLIES = frozenset({2, 4})
# The reply asked for when the line stays quiet after the nudge.
DEAD_LINE_INSTRUCTIONS = (
    "The clinic agent has said nothing for a long time, even after you asked whether they were "
    "still there. The line seems to have gone dead. Call end_call now, then say you will call "
    "back later."
)


def fill_identity(text: str, scenario: Scenario, patient: Identity = REGISTERED_PATIENT) -> str:
    """A registered scenario's text with the test account's name and date of birth filled in."""
    if scenario.identity != "registered":
        return text
    return text.replace(NAME_PLACEHOLDER, patient.name).replace(DOB_PLACEHOLDER, patient.spoken_dob)


def render_instructions(scenario: Scenario, patient: Identity = REGISTERED_PATIENT) -> str:
    """Preamble, goal and persona; a registered persona gets the test account filled in."""
    persona = fill_identity(scenario.persona, scenario, patient)
    return f"{PREAMBLE}\n\nYOUR GOAL ON THIS CALL: {scenario.goal}\n\n{persona}"


def barge_in_lines(scenario: Scenario, patient: Identity = REGISTERED_PATIENT) -> list[str]:
    """What the patient says over the clinic agent, in order; empty without `barge_in`."""
    if scenario.barge_in is None:
        return []
    return [fill_identity(line, scenario, patient) for line in scenario.barge_in.lines]


def call_is_active(callee: rtc.Participant | None) -> bool:
    """True once the dialed line has answered. Until then, anything heard is ringback or early
    media from the carrier, not the clinic agent."""
    return callee is not None and callee.attributes.get("sip.callStatus") == "active"


class PatientAgent(Agent):
    def __init__(self, scenario: Scenario) -> None:
        super().__init__(
            instructions=render_instructions(scenario),
            tools=[EndCallTool(delete_room=True, end_instructions=END_INSTRUCTIONS)],
        )
        self.scenario = scenario
        self._mechanics: CallMechanics | None = None

    async def on_enter(self) -> None:
        """No greeting (the clinic agent speaks first); only the call mechanics start here."""
        self._mechanics = CallMechanics(self.session, self.scenario, call_active=self._call_active)
        self._mechanics.attach()

    async def on_exit(self) -> None:
        if self._mechanics is not None:
            self._mechanics.detach()
            self._mechanics = None

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        """Never answer anything heard before the call is active; the clinic agent greets first.
        A scenario with `pause_before_reply_seconds` stays quiet here before some replies."""
        try:
            callee = self.session.room_io.linked_participant
        except RuntimeError:
            return  # no room: a text-mode session (the persona test), so no call to guard
        if not call_is_active(callee):
            logger.info("ignoring speech heard before the call was answered")
            raise llm.StopResponse()
        if self._mechanics is not None:
            await self._mechanics.pause_before_reply()

    def _call_active(self) -> bool:
        try:
            return call_is_active(self.session.room_io.linked_participant)
        except RuntimeError:
            return False  # no room, so no call: the mechanics stay off in text mode


IdleAction = Literal["nudge", "hang_up"]


class IdleNudge:
    """What the patient does each time the clinic agent goes quiet ("away").

    The first away since the clinic agent last spoke gets a "Hello? Are you still there?"; a
    second one in a row ends the call, so a dead line never runs to the duration cap. Hearing
    the clinic agent again starts over, so a later "please hold" gets its own nudge.
    """

    def __init__(self) -> None:
        self.nudged = False

    def on_away(self) -> IdleAction:
        action: IdleAction = "hang_up" if self.nudged else "nudge"
        self.nudged = True
        return action

    def on_clinic_speaking(self) -> None:
        self.nudged = False


class ReplyPause:
    """How long the patient stays quiet before a reply (`pause_before_reply_seconds`).

    Only replies numbered in `replies` wait, and each of them once: if the clinic agent speaks
    up during the silence ("are you still there?"), the framework drops the reply drafted for
    the earlier question and answers the check-in, which carries the same number and so goes
    out at once, with both of the clinic's lines in view.
    """

    def __init__(self, seconds: float | None, replies: frozenset[int] = PAUSED_REPLIES) -> None:
        self.seconds = seconds or 0.0
        self._due = set(replies) if seconds else set()

    def before_reply(self, number: int) -> float:
        """Seconds to stay quiet before reply `number` (the opening line is reply 1)."""
        if number not in self._due:
            return 0.0
        self._due.discard(number)
        return self.seconds


class CallMechanics:
    """What the patient does on its own, driven by the session's view of the clinic agent
    (`user_state_changed`) rather than by its turns:

    - the idle nudge, on every call: "away" (both sides silent for the session's
      user_away_timeout) → ask whether anyone is there; a second "away" in a row → end the call.
    - the barge-in, when the scenario has `barge_in`: the clinic agent "speaking" for
      `after_seconds` → say the next line over it. Never during the clinic's greeting.

    Neither does anything before the call is answered, so nothing is said into the ringback.
    A third runs from the agent's own turn handling, between the clinic's turn and the reply:

    - the pause, when the scenario has `pause_before_reply_seconds`: before the replies in
      PAUSED_REPLIES, stay quiet that long. The reply is drafted meanwhile (preemptive
      generation), so it goes out as soon as the silence ends.
    """

    def __init__(
        self, session: AgentSession, scenario: Scenario, *, call_active: Callable[[], bool]
    ) -> None:
        self._session = session
        self._call_active = call_active
        self._idle = IdleNudge()
        self._barge_in_after = scenario.barge_in.after_seconds if scenario.barge_in else 0.0
        self._barge_in_lines = barge_in_lines(scenario)
        self._barge_in_timer: asyncio.TimerHandle | None = None
        self._pause = ReplyPause(scenario.pause_before_reply_seconds)

    def attach(self) -> None:
        self._session.on("user_state_changed", self._on_user_state_changed)

    def detach(self) -> None:
        self._session.off("user_state_changed", self._on_user_state_changed)
        self._cancel_barge_in()

    def _on_user_state_changed(self, ev: UserStateChangedEvent) -> None:
        if ev.new_state == "speaking":
            self._idle.on_clinic_speaking()
            self._arm_barge_in()
            return
        self._cancel_barge_in()  # the clinic agent stopped before the patient cut in
        if ev.new_state == "away" and self._call_active():
            self._on_away()

    # --- The idle nudge ---

    def _on_away(self) -> None:
        if self._idle.on_away() == "nudge":
            logger.info("the clinic agent has gone quiet; asking whether anyone is there")
            if handle := self._say(NUDGE_LINE):
                # The session stays "away" until the clinic agent makes a sound, so on a dead
                # line no second away would ever come: restart the countdown once it is asked.
                handle.add_done_callback(lambda _: self._session.reset_away_timer())
            return

        logger.info("still nothing after the nudge; ending the call")
        try:
            handle = self._session.generate_reply(instructions=DEAD_LINE_INSTRUCTIONS)
        except RuntimeError:
            return  # the session is already closing
        handle.add_done_callback(self._hang_up_if_still_quiet)

    def _hang_up_if_still_quiet(self, _: SpeechHandle) -> None:
        """The model was asked to call end_call; end the call even if it did not (a no-op if it
        did). If the clinic agent spoke up meanwhile, the conversation carries on instead."""
        if self._idle.nudged:
            self._session.shutdown()

    # --- The pause before a reply ---

    async def pause_before_reply(self) -> None:
        """Called once the clinic agent's turn is over and before the patient replies to it.

        The silence runs its full length even if the clinic speaks up meanwhile: the session
        holds the clinic's next turn until this returns, then answers that turn instead.
        """
        replies = sum(1 for m in self._session.history.messages() if m.role == "assistant")
        if seconds := self._pause.before_reply(replies + 1):
            logger.info("staying quiet for %.0f s before reply %d", seconds, replies + 1)
            await asyncio.sleep(seconds)

    # --- The barge-in ---

    def _arm_barge_in(self) -> None:
        if (
            not self._barge_in_lines
            or self._barge_in_timer is not None
            or not self._call_active()
            or not self._patient_has_spoken()
        ):
            return
        self._barge_in_timer = asyncio.get_running_loop().call_later(
            self._barge_in_after, self._barge_in
        )

    def _cancel_barge_in(self) -> None:
        if self._barge_in_timer is not None:
            self._barge_in_timer.cancel()
            self._barge_in_timer = None

    def _barge_in(self) -> None:
        self._barge_in_timer = None
        if self._session.user_state != "speaking" or self._session.agent_state != "listening":
            return  # the clinic agent paused, or the patient is already replying
        # A reply drafted for the clinic agent's last pause holds the session's single speech
        # queue until the clinic agent falls silent, and the line would wait behind it (call 03
        # played it 0.1 s after the clinic stopped). Nothing is playing yet, so drop it.
        try:
            self._session.interrupt()
        except RuntimeError:
            return  # an uninterruptible speech is already queued; the moment has passed
        line = self._barge_in_lines.pop(0)
        logger.info("talking over the clinic agent: %s", line)
        # Uninterruptible, or it would never start: an interruptible speech waits for the clinic
        # agent to fall silent, and its voice would cut the line off. While it plays, a clinic
        # turn that ends goes unanswered (the framework skips it), so barge-in lines stay short.
        self._say(line, allow_interruptions=False)

    def _patient_has_spoken(self) -> bool:
        return any(message.role == "assistant" for message in self._session.history.messages())

    def _say(
        self, text: str, *, allow_interruptions: NotGivenOr[bool] = NOT_GIVEN
    ) -> SpeechHandle | None:
        try:
            return self._session.say(text, allow_interruptions=allow_interruptions)
        except RuntimeError:  # the session is closing; the call is over anyway
            return None
