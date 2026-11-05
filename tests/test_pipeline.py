"""`build_session` wiring, checked offline under dummy provider keys."""

import logging
from dataclasses import replace

import pytest
from livekit.agents import AgentSession
from livekit.agents.utils import is_given
from livekit.plugins import anthropic, assemblyai, cartesia, deepgram, inworld

from soop import pipeline, scenarios
from soop.config import Settings

SETTINGS = Settings(
    livekit_url="wss://example.livekit.cloud",
    livekit_api_key="key",
    livekit_api_secret="secret",
    sip_outbound_trunk_id=None,
)
PROVIDER_KEYS = (
    "ANTHROPIC_API_KEY",
    "DEEPGRAM_API_KEY",
    "ASSEMBLYAI_API_KEY",
    "INWORLD_API_KEY",
    "CARTESIA_API_KEY",
)


@pytest.fixture
def scenario():
    return scenarios.load("refill-controlled-substance")


@pytest.fixture
def dummy_keys(monkeypatch):
    for name in PROVIDER_KEYS:
        monkeypatch.setenv(name, "test-key")


async def close(session: AgentSession) -> None:
    await session.llm.aclose()  # cancels the provider prewarm before it reaches the network
    await session.aclose()


@pytest.fixture
async def session(dummy_keys, scenario):
    built = pipeline.build_session(scenario, SETTINGS)
    yield built
    await close(built)


def test_flux_ends_the_turn(session):
    assert session.turn_detection == "stt"
    assert session.options.endpointing["min_delay"] == 0.2


def test_interruptions_are_adaptive_and_resume(session):
    interruption = session.options.interruption
    assert interruption["mode"] == "adaptive"
    assert interruption["resume_false_interruption"] is True
    assert interruption["false_interruption_timeout"] == 1.5


def test_clinic_is_still_transcribed_while_the_patient_talks_over_it(session):
    assert session.options.interruption["discard_audio_if_uninterruptible"] is False


def test_preemptive_generation_and_away_timeout(session):
    assert session.options.preemptive_generation["enabled"] is True
    assert session.options.preemptive_generation["preemptive_tts"] is False  # tried, put back
    assert session.options.user_away_timeout == 20.0


def test_a_patients_own_pause_never_reads_as_the_clinic_going_away():
    assert scenarios.PAUSE_SECONDS[1] < pipeline.USER_AWAY_TIMEOUT


def test_llm_is_claude_without_temperature(session):
    llm = session.llm
    assert isinstance(llm, anthropic.LLM)
    assert llm.model == SETTINGS.llm_model
    assert not is_given(llm._opts.temperature)  # the 5.5 models reject non-default sampling
    assert llm._opts.max_tokens == 200
    assert llm._opts.caching == "ephemeral"


def test_llm_turns_thinking_off_on_every_request(session, monkeypatch):
    seen = []
    monkeypatch.setattr(anthropic.LLM, "chat", lambda self, **kwargs: seen.append(kwargs))
    session.llm.chat(chat_ctx=None)
    session.llm.chat(chat_ctx=None, extra_kwargs={"metadata": {"user_id": "x"}})
    assert seen[0]["extra_kwargs"] == {"thinking": {"type": "disabled"}}
    assert seen[1]["extra_kwargs"] == {
        "thinking": {"type": "disabled"},
        "metadata": {"user_id": "x"},
    }


@pytest.mark.parametrize(
    ("model", "off"),
    [
        ("claude-haiku-5-5", "disabled"),
        ("claude-haiku-4-5", "disabled"),
        ("claude-sonnet-5-5", "between_tools"),  # it answers "disabled" with a 400
        ("claude-sonnet-5-5-20261001", "between_tools"),  # a dated id is the same model
    ],
)
async def test_each_model_gets_the_thinking_off_value_it_accepts(
    dummy_keys, monkeypatch, model, off
):
    seen = []
    monkeypatch.setattr(anthropic.LLM, "chat", lambda self, **kwargs: seen.append(kwargs))
    patient = pipeline.build_llm(replace(SETTINGS, llm_model=model))
    patient.chat(chat_ctx=None)
    await patient.aclose()
    assert seen == [{"extra_kwargs": {"thinking": {"type": off}}, "chat_ctx": None}]


def test_stt_is_flux_with_eager_end_of_turn(session):
    stt = session.stt
    assert isinstance(stt, deepgram.STTv2)
    assert stt.model == "flux-general-en"
    assert (stt._opts.eot_threshold, stt._opts.eager_eot_threshold) == (0.8, 0.5)
    assert stt._opts.language_hint == []


async def test_a_caller_in_another_language_is_heard_by_multilingual_flux(dummy_keys, scenario):
    session = pipeline.build_session(replace(scenario, language="es"), SETTINGS)
    try:
        assert session.stt.model == "flux-general-multi"
        assert session.stt._opts.language_hint == ["en", "es"]  # the clinic opens in English
        assert session.stt._opts.eager_eot_threshold == 0.5
    finally:
        await close(session)


def test_tts_is_inworld_in_the_scenario_voice(session, scenario):
    tts = session.tts
    assert isinstance(tts, inworld.TTS)
    assert tts.model == "inworld-tts-2-flash"
    assert tts._opts.voice == scenario.voice


async def test_provider_switches(dummy_keys, scenario):
    settings = replace(SETTINGS, stt_provider="assemblyai", tts_provider="cartesia")
    session = pipeline.build_session(scenario, settings)
    try:
        assert isinstance(session.stt, assemblyai.STT)
        assert session.stt.model == "universal-3-6-pro"
        assert isinstance(session.tts, cartesia.TTS)
        assert session.tts.model == "sonic-3"
    finally:
        await close(session)


async def test_no_deprecated_options(dummy_keys, scenario, caplog):
    with caplog.at_level(logging.WARNING):
        session = pipeline.build_session(scenario, SETTINGS)
    await close(session)
    assert not [r for r in caplog.records if "deprecated" in r.getMessage()]
