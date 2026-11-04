"""`soop check`'s voice line, with Inworld's voice list faked, so nothing reaches the network."""

import pytest

from soop import cli, config, pipeline, scenarios

ENV = {
    "LIVEKIT_URL": "wss://example.livekit.cloud",
    "LIVEKIT_API_KEY": "key",
    "LIVEKIT_API_SECRET": "secret",
    "ANTHROPIC_API_KEY": "key",
    "SIP_OUTBOUND_TRUNK_ID": "ST_test",
    "DEEPGRAM_API_KEY": "key",
    "INWORLD_API_KEY": "key",
}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(config, "load_env", lambda: None)
    for name in (*ENV, "LLM_MODEL", "STT_PROVIDER", "TTS_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def account_with(voices):
    async def inworld_voices():
        return voices

    return inworld_voices


def every_scenario_voice(**languages):
    """An account with every scenario's voice, in the scenario's language unless overridden."""
    return {s.voice: frozenset({languages.get(s.voice, s.language)}) for s in scenarios.load_all()}


def voice_lines(out):
    return [line for line in out.splitlines() if line.split()[1:2] == ["voices"]]


def test_check_confirms_every_voice_and_names_the_spanish_one(env, capsys):
    env.setattr(pipeline, "inworld_voices", account_with(every_scenario_voice()))
    assert cli.check() == 0
    (line,) = voice_lines(capsys.readouterr().out)
    assert line.startswith("ok    voices")
    assert "non-English: Valeria (es)" in line


def test_check_fails_on_a_voice_in_the_wrong_language(env, capsys):
    env.setattr(pipeline, "inworld_voices", account_with(every_scenario_voice(Valeria="en")))
    assert cli.check() == 1
    assert voice_lines(capsys.readouterr().out) == [
        "FAIL  voices     14-spanish-switch: voice 'Valeria' speaks en, not es"
    ]


def test_check_fails_when_the_voices_cannot_be_listed(env, capsys):
    async def unreachable():
        raise OSError("connection refused")

    env.setattr(pipeline, "inworld_voices", unreachable)
    assert cli.check() == 1
    assert "could not list the Inworld account's voices: connection refused" in (
        capsys.readouterr().out
    )


def test_check_skips_voices_for_cartesia(env, capsys):
    env.setenv("TTS_PROVIDER", "cartesia")
    env.setenv("CARTESIA_API_KEY", "key")
    env.setattr(pipeline, "inworld_voices", account_with({}))
    assert cli.check() == 0
    assert voice_lines(capsys.readouterr().out) == []
