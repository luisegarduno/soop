"""The one module that names providers: STT, LLM, TTS and turn handling for a call."""

from __future__ import annotations

from typing import Any

from livekit.agents import NOT_GIVEN, AgentSession, NotGivenOr, TurnHandlingOptions, llm, stt, tts
from livekit.agents.utils import is_given
from livekit.plugins import anthropic, assemblyai, cartesia, deepgram, inworld

from .config import Settings
from .scenarios import Scenario

USER_AWAY_TIMEOUT = 20.0  # seconds of callee silence before "away"; long enough for "please hold"

# What turns thinking off differs by model; the wrong value is a 400 on every reply. Sonnet 5.5
# answers {"type": "disabled"} with: To turn thinking off on this model, send "thinking":
# {"type": "between_tools"}. The Haiku models refuse "between_tools".
THINKING_OFF: dict[str, dict[str, str]] = {"claude-sonnet-5-5": {"type": "between_tools"}}
DEFAULT_THINKING_OFF = {"type": "disabled"}


def build_session(scenario: Scenario, settings: Settings) -> AgentSession:
    return AgentSession(
        stt=build_stt(settings),
        llm=build_llm(settings),
        tts=build_tts(scenario, settings),
        turn_handling=build_turn_handling(),
        user_away_timeout=USER_AWAY_TIMEOUT,
    )


def build_stt(settings: Settings) -> stt.STT:
    if settings.stt_provider == "assemblyai":
        return assemblyai.STT(model="universal-3-6-pro")
    # Flux decides when the clinic agent has finished (EndOfTurn); its EagerEndOfTurn signal
    # starts the LLM early so generation overlaps the end-of-turn wait.
    return deepgram.STTv2(model="flux-general-en", eot_threshold=0.8, eager_eot_threshold=0.5)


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
        extra: dict[str, Any] = {"thinking": THINKING_OFF.get(self.model, DEFAULT_THINKING_OFF)}
        if is_given(extra_kwargs):
            extra.update(extra_kwargs)
        return super().chat(extra_kwargs=extra, **kwargs)


def build_tts(scenario: Scenario, settings: Settings) -> tts.TTS:
    if settings.tts_provider == "cartesia":
        # Cartesia voices are ids, not the Inworld names scenarios carry: keep its default voice.
        return cartesia.TTS(model="sonic-3")
    return inworld.TTS(model="inworld-tts-2-flash", voice=scenario.voice)


def build_turn_handling() -> TurnHandlingOptions:
    return TurnHandlingOptions(
        # The STT's own end-of-turn signal commits the turn; min_delay is added after it
        # (max_delay has no effect in this mode).
        turn_detection="stt",
        endpointing={"min_delay": 0.2},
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
        preemptive_generation={"enabled": True},
    )
