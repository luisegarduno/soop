"""The patient persona in text mode, through the real Anthropic plugin, graded by an LLM judge.

Skipped unless ANTHROPIC_API_KEY and the LiveKit credentials are available (environment or
`.env`). The judge runs through LiveKit Inference because `judge()` forces temperature 0,
which the 5.5 Claude models reject. `LIVEKIT_EVALS_VERBOSE=1` prints the conversation.
"""

import os

import pytest
from dotenv import dotenv_values, find_dotenv
from livekit.agents import AgentSession, inference

from soop import config, pipeline, scenarios
from soop.patient import PatientAgent

GREETING = "Thanks for calling Pivot Point Orthopedics, how can I help you today?"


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
