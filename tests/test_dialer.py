"""Dispatch metadata, room names, call ids, the SIP request and the waits, all offline."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from livekit import api

from soop import config, dialer
from soop.config import NotAllowedNumber
from soop.dialer import CallOverrun, CallSpec, DialerError

# --- One call's identity ---


def test_room_directory_and_metadata_name_the_call_and_the_scenario():
    call = CallSpec("refill-controlled-substance", "07")
    assert call.room == "soop-07-refill-controlled-substance"
    assert call.dir_name == "07-refill-controlled-substance"
    assert json.loads(call.metadata()) == {
        "scenario": "refill-controlled-substance",
        "call_id": "07",
    }


def test_metadata_round_trips_through_the_job():
    call = CallSpec("office-faq", "13")
    assert CallSpec.from_metadata(call.metadata()) == call


@pytest.mark.parametrize("metadata", ["", "{}", '{"scenario": "office-faq"}', "not json", "[1]"])
def test_metadata_that_is_not_a_call_is_refused(metadata):
    with pytest.raises(ValueError, match="not a soop call"):
        CallSpec.from_metadata(metadata)


@pytest.mark.parametrize("call_id", ["7", "", "ab", "07a"])
def test_call_id_must_be_two_or_more_digits(call_id):
    with pytest.raises(ValueError):
        CallSpec("office-faq", call_id)


# --- Chronological call ids ---


def make_dirs(root, *names):
    for name in names:
        (root / name).mkdir(parents=True)


def test_first_call_is_01(tmp_path):
    assert dialer.next_call_id(tmp_path / "recordings") == "01"
    assert dialer.next_call_id(tmp_path) == "01"


def test_next_call_id_follows_the_highest_whatever_the_scenario(tmp_path):
    make_dirs(tmp_path, "01-new-patient-scheduling", "02-office-faq", "07-refill-routine")
    assert dialer.next_call_id(tmp_path) == "08"


def test_next_call_id_counts_calls_moved_to_early_and_ignores_the_rest(tmp_path):
    make_dirs(tmp_path, "02-office-faq", "early/05-office-faq", "notes", "README-dir")
    (tmp_path / "09-not-a-directory").write_text("")
    assert dialer.next_call_id(tmp_path) == "06"


def test_call_ids_grow_past_99(tmp_path):
    make_dirs(tmp_path, "99-office-faq")
    assert dialer.next_call_id(tmp_path) == "100"


def test_call_id_taken_finds_the_directory_using_it(tmp_path):
    make_dirs(tmp_path, "03-office-faq", "early/04-barge-in")
    assert dialer.call_id_taken(tmp_path, "03") == tmp_path / "03-office-faq"
    assert dialer.call_id_taken(tmp_path, "04") == tmp_path / "early" / "04-barge-in"
    assert dialer.call_id_taken(tmp_path, "05") is None


# --- The SIP request ---


def test_sip_request_dials_the_test_line_and_caps_ringing_and_duration():
    request = dialer.sip_request("soop-01-office-faq", "ST_trunk", max_minutes=4)
    assert request.sip_call_to == config.TEST_LINE == "+18054398008"
    assert request.room_name == "soop-01-office-faq"
    assert request.sip_trunk_id == "ST_trunk"
    assert request.participant_identity == dialer.CALLEE_IDENTITY
    assert request.wait_until_answered is True
    assert request.ringing_timeout.seconds == 30
    assert request.max_call_duration.seconds == 4 * 60


def test_sip_request_refuses_a_destination_edited_away_from_the_allowlist(monkeypatch):
    monkeypatch.setattr(config, "TEST_LINE", config.PRODUCTION_LINE)
    with pytest.raises(NotAllowedNumber):
        dialer.sip_request("soop-01-office-faq", "ST_trunk", max_minutes=4)


@pytest.mark.parametrize("max_minutes", [0, config.MAX_CALL_MINUTES + 1])
def test_sip_request_never_exceeds_the_call_cap(max_minutes):
    with pytest.raises(ValueError):
        dialer.sip_request("soop-01-office-faq", "ST_trunk", max_minutes=max_minutes)


def test_call_timeout_covers_ringing_the_call_and_a_spare_minute():
    assert dialer.call_timeout_s(4) == 30 + 240 + 60


# --- Waiting on LiveKit ---


class FakeLiveKit:
    """Stands in for api.LiveKitAPI: the room is listed for `open_polls` polls, then gone."""

    def __init__(self, open_polls, *, delete_error=None):
        self.open_polls = open_polls
        self.polls = 0
        self.deleted = []
        self.delete_error = delete_error
        self.room = SimpleNamespace(list_rooms=self._list_rooms, delete_room=self._delete_room)

    async def _list_rooms(self, request):
        self.polls += 1
        open_now = self.polls <= self.open_polls
        return SimpleNamespace(rooms=[SimpleNamespace(name=n) for n in request.names if open_now])

    async def _delete_room(self, request):
        if self.delete_error:
            raise self.delete_error
        self.deleted.append(request.room)


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(dialer, "POLL_INTERVAL_S", 0.0)


async def test_wait_returns_once_the_room_is_gone(fast):
    lk = FakeLiveKit(open_polls=3)
    await dialer.wait_for_room_to_close(lk, "soop-01-office-faq", timeout=60)
    assert lk.polls == 4


async def test_wait_raises_when_the_call_outlives_its_time(fast):
    with pytest.raises(CallOverrun, match="still open"):
        await dialer.wait_for_room_to_close(FakeLiveKit(open_polls=10**9), "r", timeout=0.01)


async def test_wait_gives_a_new_room_time_to_appear(fast, monkeypatch):
    monkeypatch.setattr(dialer, "ROOM_APPEAR_GRACE_S", 0.05)
    lk = FakeLiveKit(open_polls=0)
    await dialer.wait_for_room_to_close(lk, "r", timeout=60)
    assert lk.polls > 1  # an unlisted room was not taken for a finished call straight away


async def test_wait_stops_when_the_guard_raises(fast):
    def worker_died():
        raise DialerError("the worker exited")

    with pytest.raises(DialerError, match="worker exited"):
        await dialer.wait_for_room_to_close(FakeLiveKit(1), "r", timeout=60, guard=worker_died)


async def test_wait_ends_when_the_job_has_finished_though_the_room_is_open(fast):
    lk = FakeLiveKit(open_polls=10**9)  # a crashed job leaves its room behind
    await dialer.wait_for_room_to_close(lk, "r", timeout=60, finished=lambda: lk.polls >= 2)
    assert lk.polls == 2


async def test_hang_up_deletes_the_room_and_tolerates_it_being_gone():
    lk = FakeLiveKit(0)
    await dialer.hang_up(lk, "soop-01-office-faq")
    assert lk.deleted == ["soop-01-office-faq"]
    gone = api.ServerError(api.ServerErrorCode.NOT_FOUND, "room not found", status=404)
    await dialer.hang_up(FakeLiveKit(0, delete_error=gone), "r")


async def test_hang_up_reports_other_failures():
    denied = api.ServerError(api.ServerErrorCode.PERMISSION_DENIED, "no", status=403)
    with pytest.raises(api.ServerError):
        await dialer.hang_up(FakeLiveKit(0, delete_error=denied), "r")


async def test_wait_for_file(tmp_path):
    path = tmp_path / "report.json"
    asyncio.get_running_loop().call_later(0.05, path.write_text, "{}")
    await dialer.wait_for_file(path, timeout=5)
    with pytest.raises(DialerError, match="did not appear"):
        await dialer.wait_for_file(tmp_path / "missing.json", timeout=0.01)
