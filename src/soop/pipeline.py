"""The one module that names providers: STT, LLM, TTS and turn handling for a call."""

from __future__ import annotations

from typing import Any

import aiohttp
from livekit.agents import NOT_GIVEN, AgentSession, NotGivenOr, TurnHandlingOptions, llm, stt, tts
from livekit.agents.utils import is_given
from livekit.plugins import anthropic, assemblyai, cartesia, deepgram, inworld

from .config import Settings
from .scenarios import DEFAULT_LANGUAGE, Scenario

USER_AWAY_TIMEOUT = 20.0  # seconds of callee silence before "away"; long enough for "please hold"

# Flux's end-of-turn thresholds. EndOfTurn at 0.8 (its default is 0.7): a reply into the clinic
# agent's mid-sentence pause sounds robotic, so the end of a turn has to be fairly sure.
# EagerEndOfTurn at 0.5 starts drafting the reply early. 0.4 was tried on calls 19-28 and put
# back: drafts per reply rose from 2.35 to 2.96 and the share of replies with a head start fell
# from 48% to 28%, because more drafts were thrown away (iteration log, 2026-11-04).
EOT_THRESHOLD = 0.8
EAGER_EOT_THRESHOLD = 0.5
MIN_ENDPOINTING_DELAY = 0.2  # added after Flux's EndOfTurn; max_delay has no effect in this mode

INWORLD_MODEL = "inworld-tts-2-flash"

# What turns thinking off differs by model; the wrong value is a 400 on every reply. Sonnet 5.5
# answers {"type": "disabled"} with: To turn thinking off on this model, send "thinking":
# {"type": "between_tools"}. The Haiku models refuse "between_tools". Keyed by model family, so
# a dated id (claude-sonnet-5-5-20261001) gets its family's value; see thinking_off().
THINKING_OFF: dict[str, dict[str, str]] = {"claude-sonnet-5-5": {"type": "between_tools"}}
DEFAULT_THINKING_OFF = {"type": "disabled"}


def thinking_off(model: str) -> dict[str, str]:
    """The "thinking" value that turns thinking off on `model`: its family's in THINKING_OFF,
    matched as the whole id or as a prefix before a dash, or else DEFAULT_THINKING_OFF."""
    for family, off in THINKING_OFF.items():
        if model == family or model.startswith(f"{family}-"):
            return off
    return DEFAULT_THINKING_OFF


def build_session(scenario: Scenario, settings: Settings) -> AgentSession:
    return AgentSession(
        stt=build_stt(scenario, settings),
        llm=build_llm(settings),
        tts=build_tts(scenario, settings),
        turn_handling=build_turn_handling(),
        user_away_timeout=USER_AWAY_TIMEOUT,
    )


def build_stt(scenario: Scenario, settings: Settings) -> stt.STT:
    if settings.stt_provider == "assemblyai":
        return assemblyai.STT(model="universal-3-6-pro")
    # Flux decides when the clinic agent has finished (EndOfTurn); its EagerEndOfTurn signal
    # starts the LLM early so generation overlaps the end-of-turn wait.
    if scenario.language != DEFAULT_LANGUAGE:
        # The clinic opens in English and may switch to the caller's language.
        return deepgram.STTv2(
            model="flux-general-multi",
            language_hint=[DEFAULT_LANGUAGE, scenario.language],
            eot_threshold=EOT_THRESHOLD,
            eager_eot_threshold=EAGER_EOT_THRESHOLD,
        )
    return deepgram.STTv2(
        model="flux-general-en",
        eot_threshold=EOT_THRESHOLD,
        eager_eot_threshold=EAGER_EOT_THRESHOLD,
    )


def build_llm(settings: Settings) -> anthropic.LLM:
    # Never pass `temperature`: the 5.5 models reject non-default sampling with a 400.
    return PatientLLM(model=settings.llm_model, max_tokens=200, caching="ephemeral")


class PatientLLM(anthropic.LLM):
    """The Anthropic plugin with thinking turned off, which the plugin has no option for.

    The 5.5 models think adaptively by default. On call 02 four replies spent the whole
    max_tokens on thinking and nothing was spoken; given room to finish (call 04), thinking
    tripled the time to the first word. Off, a reply starts in about 0.7 s.
    """

    def chat(
        self, *, extra_kwargs: NotGivenOr[dict[str, Any]] = NOT_GIVEN, **kwargs: Any
    ) -> llm.LLMStream:
        extra: dict[str, Any] = {"thinking": thinking_off(self.model)}
        if is_given(extra_kwargs):
            extra.update(extra_kwargs)
        return super().chat(extra_kwargs=extra, **kwargs)


def build_tts(scenario: Scenario, settings: Settings) -> tts.TTS:
    if settings.tts_provider == "cartesia":
        # Cartesia voices are ids, not the Inworld names scenarios carry: keep its default voice.
        return cartesia.TTS(model="sonic-3")
    return inworld.TTS(model=INWORLD_MODEL, voice=scenario.voice)


async def inworld_voices() -> dict[str, frozenset[str]]:
    """Every voice the Inworld account (INWORLD_API_KEY) can use, with the languages it speaks."""
    async with aiohttp.ClientSession() as http:
        listed = await inworld.TTS(model=INWORLD_MODEL, http_session=http).list_voices()
    return {v["voiceId"]: frozenset(v.get("languages") or ()) for v in listed if "voiceId" in v}


def build_turn_handling() -> TurnHandlingOptions:
    return TurnHandlingOptions(
        # The STT's own end-of-turn signal commits the turn; min_delay is added after it
        # (max_delay has no effect in this mode).
        turn_detection="stt",
        endpointing={"min_delay": MIN_ENDPOINTING_DELAY},
        # Explicit, because the framework only defaults to adaptive when hosted or in dev mode.
        interruption={
            "mode": "adaptive",
            "resume_false_interruption": True,
            "false_interruption_timeout": 1.5,
            # Keep transcribing the clinic agent while the patient talks over it (a barge-in
            # line is the only uninterruptible speech). The default drops that audio to keep a
            # speaker's echo out of the STT; the callee's phone track carries no echo of ours.
            "discard_audio_if_uninterruptible": False,
        },
        # Only the text is drafted early. Drafting the audio too (preemptive_tts) was tried on
        # calls 19-28 and put back: first audio stayed at a median 0.18 s, and the characters
        # synthesized per character spoken went from 1.25 to 1.53.
        preemptive_generation={"enabled": True},
    )
