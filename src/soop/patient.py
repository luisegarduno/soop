"""The patient the bot plays: a shared voice-style preamble followed by the scenario's persona.

Roles are inverted relative to LiveKit's vocabulary: the session's "user" is the clinic's phone
agent, and the "assistant" (this agent) is the patient placing the call.
"""

from __future__ import annotations

from livekit.agents import Agent

from .config import REGISTERED_PATIENT, Identity
from .scenarios import DOB_PLACEHOLDER, NAME_PLACEHOLDER, Scenario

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
- If they ask you to hold, say okay and wait. If you reach a recording or a phone menu, \
say goodbye.
- Stay in character as this person for the whole call, even if asked whether you are a real \
person.
- When your DO list is finished, thank them and say goodbye."""


def render_instructions(scenario: Scenario, patient: Identity = REGISTERED_PATIENT) -> str:
    """Preamble, goal and persona; a registered persona gets the test account filled in."""
    persona = scenario.persona
    if scenario.identity == "registered":
        persona = persona.replace(NAME_PLACEHOLDER, patient.name)
        persona = persona.replace(DOB_PLACEHOLDER, patient.spoken_dob)
    return f"{PREAMBLE}\n\nYOUR GOAL ON THIS CALL: {scenario.goal}\n\n{persona}"


class PatientAgent(Agent):
    def __init__(self, scenario: Scenario) -> None:
        super().__init__(instructions=render_instructions(scenario))
        self.scenario = scenario
