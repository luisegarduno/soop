"""`soop check`'s voice line, with Inworld's voice list faked, and placing a call, with LiveKit
faked, so nothing reaches the network."""

import asyncio

import aiohttp
import pytest
from livekit import api

from soop import cli, config, dialer, pipeline, scenarios
from soop.dialer import CallSpec, DialerError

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


# --- Placing a call ---

SETTINGS = config.Settings(
    livekit_url="wss://example.livekit.cloud",
    livekit_api_key="key",
    livekit_api_secret="secret",
    sip_outbound_trunk_id="ST_test",
)
SCENARIO = scenarios.load("refill-controlled-substance")
SPEC = CallSpec(SCENARIO.id, "99")


class FakeLiveKitAPI:
    """Stands in for api.LiveKitAPI; the faked dialer functions never look inside it."""

    def __init__(self, *args):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False


@pytest.fixture
def livekit(monkeypatch):
    """A call that is dispatched and ends; returns the rooms deleted to hang up."""
    hung_up = []

    async def nothing(*args, **kwargs):
        return None

    async def hang_up(lkapi, room):
        hung_up.append(room)

    monkeypatch.setattr(api, "LiveKitAPI", FakeLiveKitAPI)
    monkeypatch.setattr(dialer, "create_dispatch", nothing)
    monkeypatch.setattr(dialer, "wait_for_room_to_close", nothing)
    monkeypatch.setattr(dialer, "wait_for_file", nothing)
    monkeypatch.setattr(dialer, "hang_up", hang_up)
    return hung_up


@pytest.mark.parametrize(
    "error",
    [
        DialerError("no report.json within 120 s"),
        dialer.WorkerExited("the worker exited with code 1"),
        asyncio.CancelledError(),  # Ctrl+C
    ],
)
async def test_the_call_is_hung_up_when_its_report_never_comes(
    livekit, monkeypatch, tmp_path, error
):
    async def no_report(*args, **kwargs):
        raise error

    monkeypatch.setattr(dialer, "wait_for_file", no_report)
    with pytest.raises(type(error)):
        await cli._dispatch_and_wait(SETTINGS, SCENARIO, SPEC, tmp_path, None)
    assert livekit == [SPEC.room]


async def test_a_dropped_connection_to_livekit_is_one_failed_call(monkeypatch):
    async def disconnected(*args):
        raise aiohttp.ServerDisconnectedError()  # an aiohttp.ClientError, not an OSError

    monkeypatch.setattr(cli, "_dispatch_and_wait", disconnected)
    with pytest.raises(DialerError, match="request to LiveKit failed: Server disconnected"):
        await cli._place_call(SETTINGS, SCENARIO, SPEC, None)
