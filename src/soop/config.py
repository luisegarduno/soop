"""Configuration: the dial allowlist, the registered test identity, and settings from `.env`.

The destination number is deliberately not configuration. It is a constant checked against a
one-entry allowlist when this module is imported, so a bad edit fails before anything can dial.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, get_args

from dotenv import find_dotenv, load_dotenv

# --- Where calls may go ---

TEST_LINE = "+18054398008"  # the designated test line: the only number this project dials
ALLOWED_NUMBERS = frozenset({TEST_LINE})
PRODUCTION_LINE = "+16156451400"  # (615) 645-1400, the clinic's production line: never dialed

MAX_CALL_MINUTES = 5  # hard cap on any one call; scenarios may ask for less, never more


class NotAllowedNumber(ValueError):
    """Raised for any destination outside `ALLOWED_NUMBERS`."""


def _to_e164(number: str) -> str:
    """Normalize US spellings such as "(805) 439-8008" to E.164; leave anything else as is."""
    compact = re.sub(r"[\s().-]", "", number)
    if re.fullmatch(r"[0-9]{10}", compact):
        return f"+1{compact}"
    if re.fullmatch(r"1[0-9]{10}", compact):
        return f"+{compact}"
    return compact


def assert_dialable(number: str) -> str:
    """Return `number` in E.164 form if this project may dial it, else raise `NotAllowedNumber`."""
    e164 = _to_e164(number)
    if e164 not in ALLOWED_NUMBERS:
        raise NotAllowedNumber(
            f"refusing to dial {number!r}: the only number this project calls is {TEST_LINE}"
        )
    return e164


def check_allowlist() -> None:
    """Raise `NotAllowedNumber` unless the allowlist is exactly the test line, in E.164 form."""
    if not re.fullmatch(r"\+1[0-9]{10}", TEST_LINE):
        raise NotAllowedNumber(f"TEST_LINE {TEST_LINE!r} is not a US number in E.164 form")
    if frozenset({TEST_LINE}) != ALLOWED_NUMBERS:
        raise NotAllowedNumber(f"ALLOWED_NUMBERS must hold only TEST_LINE, got {ALLOWED_NUMBERS}")
    if PRODUCTION_LINE in ALLOWED_NUMBERS:
        raise NotAllowedNumber("the production line must never be on the allowlist")
    assert_dialable(TEST_LINE)


check_allowlist()


# --- Who the patient is ---


@dataclass(frozen=True)
class Identity:
    name: str
    dob: str  # ISO 8601 date

    def __post_init__(self) -> None:
        date.fromisoformat(self.dob)  # a malformed date fails at import, not mid-call

    @property
    def spoken_dob(self) -> str:
        """The date of birth the way a caller says it: "July 4, 2000"."""
        born = date.fromisoformat(self.dob)
        return f"{born:%B} {born.day}, {born.year}"


REGISTERED_PATIENT = Identity(name="L G", dob="2000-07-04")  # the vendor test account


# --- Settings from the environment ---

SttProvider = Literal["deepgram", "assemblyai"]
TtsProvider = Literal["inworld", "cartesia"]

# Needed by everything that talks to a model, including the text-mode persona test.
REQUIRED_ENV = ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "ANTHROPIC_API_KEY")

STT_KEYS: dict[str, str] = {"deepgram": "DEEPGRAM_API_KEY", "assemblyai": "ASSEMBLYAI_API_KEY"}
TTS_KEYS: dict[str, str] = {"inworld": "INWORLD_API_KEY", "cartesia": "CARTESIA_API_KEY"}


class ConfigError(ValueError):
    """The environment is missing a variable or holds an invalid value."""


@dataclass(frozen=True)
class Settings:
    """Read once from the environment (and `.env`); never from command-line arguments."""

    livekit_url: str
    livekit_api_key: str
    livekit_api_secret: str
    sip_outbound_trunk_id: str | None  # optional until `soop call` needs it
    llm_model: str = "claude-haiku-5-5"  # claude-sonnet-5-5 is the iteration switch
    stt_provider: SttProvider = "deepgram"
    tts_provider: TtsProvider = "inworld"
    agent_name: str = "soop-patient"
    worker_port: int = 8089
    recordings_dir: Path = Path("recordings")


def call_env(stt_provider: SttProvider, tts_provider: TtsProvider) -> tuple[str, ...]:
    """Variables a real phone call needs on top of `REQUIRED_ENV`."""
    return ("SIP_OUTBOUND_TRUNK_ID", STT_KEYS[stt_provider], TTS_KEYS[tts_provider])


def load_env() -> None:
    """Load `.env` (searched upward from the working directory); real environment variables win."""
    path = find_dotenv(usecwd=True)
    if path:
        load_dotenv(path, override=False)


def missing_env(names: tuple[str, ...]) -> list[str]:
    """The subset of `names` that is unset or blank."""
    return [name for name in names if not _env(name)]


def load_settings() -> Settings:
    load_env()
    missing = missing_env(("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"))
    if missing:
        raise ConfigError(f"missing environment variable(s): {', '.join(missing)}")

    # Unset optional variables keep the dataclass defaults.
    optional = {}
    if llm_model := _env("LLM_MODEL"):
        optional["llm_model"] = llm_model
    if stt_provider := _env("STT_PROVIDER"):
        optional["stt_provider"] = _one_of("STT_PROVIDER", stt_provider, get_args(SttProvider))
    if tts_provider := _env("TTS_PROVIDER"):
        optional["tts_provider"] = _one_of("TTS_PROVIDER", tts_provider, get_args(TtsProvider))

    return Settings(
        livekit_url=_env("LIVEKIT_URL"),
        livekit_api_key=_env("LIVEKIT_API_KEY"),
        livekit_api_secret=_env("LIVEKIT_API_SECRET"),
        sip_outbound_trunk_id=_env("SIP_OUTBOUND_TRUNK_ID") or None,
        **optional,
    )


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _one_of(name: str, value: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise ConfigError(f"{name} must be one of {', '.join(choices)}; got {value!r}")
    return value
