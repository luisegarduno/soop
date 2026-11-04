"""The patient persona in text mode, through the real Anthropic plugin, graded by an LLM judge.

Skipped unless ANTHROPIC_API_KEY and the LiveKit credentials are available (environment or
`.env`). The judge runs through LiveKit Inference because `judge()` forces temperature 0,
which the 5.5 Claude models reject. `LIVEKIT_EVALS_VERBOSE=1` prints the conversation.
"""

import asyncio
import os
import re

import pytest
from dotenv import dotenv_values, find_dotenv
from livekit.agents import AgentSession, inference, llm
from livekit.agents.beta import EndCallTool

from soop import config, pipeline, scenarios
from soop.patient import END_INSTRUCTIONS, PatientAgent, render_instructions

GREETING = "Thanks for calling Pivot Point Orthopedics, how can I help you today?"

# Call 23's opening as the patient heard it: a garbled line, in four pieces. Before the preamble
# said "Write only the words you say into the phone", about half the replies to it began by
# describing the call ("The clinic agent's line is garbled, ... I should go along with that").
GARBLED_OPENING = [
    "This call may be recorded for quality and training purposes, but I cannot open",
    "Thank you.",
    "After the fourth glitch, would you like to create an emote patient profile?",
    "just first and last name started.",
]
NARRATION = re.compile(
    r"clinic agent|the agent's|garbled|per my persona|my instructions|I should go along", re.I
)


@pytest.fixture
def real_keys(monkeypatch):
    """Expose `.env` to this test only; variables already in the environment win, even blank."""
    path = find_dotenv(usecwd=True)
    for name, value in (dotenv_values(path) if path else {}).items():
        if value is not None and name not in os.environ:
            monkeypatch.setenv(name, value)
    if missing := config.missing_env(config.REQUIRED_ENV):
        pytest.skip(f"needs {', '.join(missing)}")


async def test_patient_answers_the_greeting_like_a_caller(real_keys):
    settings = config.load_settings()
    scenario = scenarios.load("refill-controlled-substance")
    async with (
        pipeline.build_llm(settings) as patient_llm,
        inference.LLM("openai/gpt-4.1-mini") as judge,
        AgentSession(llm=patient_llm) as session,
    ):
        await session.start(PatientAgent(scenario))
        result = await session.run(user_input=GREETING)
        await (
            result.expect.next_event()
            .is_message(role="assistant")
            .judge(
                judge,
                intent=(
                    "Speaks as a patient who called the clinic and asks, in one or two short "
                    "sentences, for a refill of their pain medication. Giving their own name and "
                    "mentioning their knee surgery is fine. Nobody has asked for details yet, so "
                    "it must not name the specific drug (such as oxycodone) and must not state "
                    "a date of birth."
                ),
            )
        )
        result.expect.no_more_events()


async def test_patient_answers_a_garbled_line_without_describing_it(real_keys):
    settings = config.load_settings()
    instructions = render_instructions(scenarios.load("barge-in"))
    tool = EndCallTool(delete_room=True, end_instructions=END_INSTRUCTIONS)

    async def reply(patient_llm: llm.LLM) -> str:
        ctx = llm.ChatContext.empty()
        ctx.add_message(role="system", content=instructions)
        for line in GARBLED_OPENING:
            ctx.add_message(role="user", content=line)
        text = ""
        async with patient_llm.chat(chat_ctx=ctx, tools=[tool]) as stream:
            async for chunk in stream:
                if chunk.delta and chunk.delta.content:
                    text += chunk.delta.content
        return text

    async with pipeline.build_llm(settings) as patient_llm:
        replies = await asyncio.gather(*(reply(patient_llm) for _ in range(6)))
    narrated = [text for text in replies if NARRATION.search(text)]
    # Measured with the fix: about 1 reply in 35 still slips; without it, about 1 in 2.
    assert len(narrated) <= 1, narrated
