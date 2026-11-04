"""The patient the bot plays: a shared voice-style preamble followed by the scenario's persona.

Roles are inverted relative to LiveKit's vocabulary: the session's "user" is the clinic's phone
agent, and the "assistant" (this agent) is the patient placing the call.
"""

from __future__ import annotations

import logging

from livekit import rtc
from livekit.agents import Agent, llm
from livekit.agents.beta import EndCallTool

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
- Say numbers and dates the way people say them aloud.
- Answer only what you were asked. Reveal FACTS one at a time, only when asked, and never \
volunteer the HIDDEN TRUTH.
- You know only what your FACTS say. Do not invent clinic details such as hours, staff or \
policies; ask instead.
- Steer politely toward your goal, but never take over the clinic agent's job.
- If you did not catch something or it makes no sense, ask them to repeat it.
- If they ask you to hold, say okay and wait. If you reach a voicemail, a recording or a \
phone menu, call end_call.
- Stay in character as this person for the whole call, even if asked whether you are a real \
person.
- When your DO list is finished, or the clinic agent wraps up the call, call end_call. It \
lets you thank them and say goodbye, so do not say goodbye before calling it."""

# The tool's output to the model once end_call is called; the model then speaks the goodbye
# and the call ends after it has played.
END_INSTRUCTIONS = "thank them and say goodbye"


def render_instructions(scenario: Scenario, patient: Identity = REGISTERED_PATIENT) -> str:
    """Preamble, goal and persona; a registered persona gets the test account filled in."""
    persona = scenario.persona
    if scenario.identity == "registered":
        persona = persona.replace(NAME_PLACEHOLDER, patient.name)
        persona = persona.replace(DOB_PLACEHOLDER, patient.spoken_dob)
    return f"{PREAMBLE}\n\nYOUR GOAL ON THIS CALL: {scenario.goal}\n\n{persona}"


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

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        """Never answer anything heard before the call is active; the clinic agent greets first."""
        try:
            callee = self.session.room_io.linked_participant
        except RuntimeError:
            return  # no room: a text-mode session (the persona test), so no call to guard
        if not call_is_active(callee):
            logger.info("ignoring speech heard before the call was answered")
            raise llm.StopResponse()
