import pytest

from soop import config
from soop.config import ConfigError, NotAllowedNumber, assert_dialable


@pytest.mark.parametrize(
    "number", ["+18054398008", "+1 (805) 439-8008", "805-439-8008", "1.805.439.8008"]
)
def test_accepts_the_test_line_in_any_common_spelling(number):
    assert assert_dialable(number) == config.TEST_LINE


@pytest.mark.parametrize(
    "number",
    [
        "+16156451400",  # the production line
        "(615) 645-1400",
        "615-645-1400",
        "16156451400",
        "+18054398009",  # one digit off
        "+180543980080",
        "+1805439800",
        "+448054398008",
        "911",
        "",
    ],
)
def test_refuses_every_other_number(number):
    with pytest.raises(NotAllowedNumber):
        assert_dialable(number)


def test_allowlist_holds_only_the_test_line():
    assert {config.TEST_LINE} == config.ALLOWED_NUMBERS
    assert config.PRODUCTION_LINE not in config.ALLOWED_NUMBERS
    config.check_allowlist()


def test_allowlist_check_catches_a_widened_allowlist(monkeypatch):
    widened = frozenset({config.TEST_LINE, config.PRODUCTION_LINE})
    monkeypatch.setattr(config, "ALLOWED_NUMBERS", widened)
    with pytest.raises(NotAllowedNumber):
        config.check_allowlist()


def test_registered_patient_date_of_birth_reads_naturally():
    assert config.REGISTERED_PATIENT.spoken_dob == "July 4, 2000"


@pytest.fixture
def env(monkeypatch):
    """A controlled environment: no `.env` file, only the variables a test sets."""
    monkeypatch.setattr(config, "load_env", lambda: None)
    for name in (
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "SIP_OUTBOUND_TRUNK_ID",
        "LLM_MODEL",
        "STT_PROVIDER",
        "TTS_PROVIDER",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LIVEKIT_URL", "wss://example.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "secret")
    return monkeypatch


def test_settings_defaults(env):
    settings = config.load_settings()
    assert settings.livekit_url == "wss://example.livekit.cloud"
    assert settings.sip_outbound_trunk_id is None
    assert settings.llm_model == "claude-haiku-5-5"
    assert (settings.stt_provider, settings.tts_provider) == ("deepgram", "inworld")


def test_settings_switches(env):
    env.setenv("LLM_MODEL", "claude-sonnet-5-5")
    env.setenv("STT_PROVIDER", "assemblyai")
    env.setenv("TTS_PROVIDER", "cartesia")
    env.setenv("SIP_OUTBOUND_TRUNK_ID", "ST_test")
    settings = config.load_settings()
    assert settings.llm_model == "claude-sonnet-5-5"
    assert (settings.stt_provider, settings.tts_provider) == ("assemblyai", "cartesia")
    assert settings.sip_outbound_trunk_id == "ST_test"


def test_settings_name_the_missing_variable(env):
    env.setenv("LIVEKIT_API_SECRET", "  ")
    with pytest.raises(ConfigError, match="LIVEKIT_API_SECRET"):
        config.load_settings()


def test_settings_reject_an_unknown_provider(env):
    env.setenv("STT_PROVIDER", "whisper")
    with pytest.raises(ConfigError, match="STT_PROVIDER"):
        config.load_settings()


def test_call_env_follows_the_provider_switches():
    assert config.call_env("deepgram", "inworld") == (
        "SIP_OUTBOUND_TRUNK_ID",
        "DEEPGRAM_API_KEY",
        "INWORLD_API_KEY",
    )
    assert config.call_env("assemblyai", "cartesia")[1:] == (
        "ASSEMBLYAI_API_KEY",
        "CARTESIA_API_KEY",
    )
