"""Dispatch metadata, room names, call ids, the SIP request, the waits and the campaign loop,
all offline."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from livekit import api

from soop import config, dialer, scenarios
from soop.config import NotAllowedNumber
from soop.dialer import CallOverrun, CallResult, CallSpec, DialerError, WorkerExited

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


def test_moving_the_check_calls_to_early_frees_no_id(tmp_path):
    # The real layout after Phase 5: call 01, check calls 02-06 under early/, campaign 07-18.
    check_calls = [f"early/{n:02d}-new-patient-scheduling" for n in range(2, 7)]
    campaign = [f"{n:02d}-office-faq" for n in range(7, 19)]
    make_dirs(tmp_path, "01-refill-controlled-substance", *check_calls, *campaign)
    (tmp_path / "findings_overall.md").write_text("")
    assert dialer.next_call_id(tmp_path) == "19"
    assert dialer.call_id_taken(tmp_path, "02") == tmp_path / check_calls[0]
    assert [dialer.call_number(d) for d in dialer.call_dirs(tmp_path)] == list(range(1, 19))


def test_call_ids_grow_past_99(tmp_path):
    make_dirs(tmp_path, "99-office-faq")
    assert dialer.next_call_id(tmp_path) == "100"


def test_call_dirs_lists_every_call_in_call_order(tmp_path):
    make_dirs(tmp_path, "10-barge-in", "early/02-office-faq", "09-office-faq", "notes", "100-x")
    assert [d.name for d in dialer.call_dirs(tmp_path)] == [
        "02-office-faq",
        "09-office-faq",
        "10-barge-in",
        "100-x",
    ]
    assert dialer.call_dirs(tmp_path / "missing") == []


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


# --- The campaign ---


class FakeCalls:
    """Stands in for one call each: `outcomes` says how each goes, in order ("ok", "failed",
    "no-dir", or an exception to raise). Calls that got through leave their directory."""

    def __init__(self, recordings, *outcomes):
        self.recordings = recordings
        self.outcomes = list(outcomes)
        self.placed = []

    async def __call__(self, scenario, call):
        self.placed.append((scenario.id, call.call_id))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        out_dir = self.recordings / call.dir_name
        if outcome != "no-dir":
            out_dir.mkdir(parents=True)
        error = None if outcome == "ok" else "call not answered: 480 Temporarily Unavailable"
        return CallResult(
            call, out_dir, duration_s=90.0, close_reason="USER_INITIATED", error=error
        )


@pytest.fixture
def planned():
    return scenarios.load_all()[:5]


async def campaign(recordings, planned, calls, **kwargs):
    return await dialer.run_campaign(planned, calls, recordings, pause_s=0, **kwargs)


async def test_campaign_places_one_call_per_scenario_with_chronological_ids(tmp_path, planned):
    make_dirs(tmp_path, "01-refill-controlled-substance")  # call 01 happened before
    calls = FakeCalls(tmp_path, *["ok"] * 5)
    seen = []
    results = await campaign(tmp_path, planned, calls, on_result=seen.append)
    assert calls.placed == [(s.id, f"{n:02d}") for n, s in enumerate(planned, start=2)]
    assert seen == results and all(r.ok for r in results)
    assert results[0].out_dir == tmp_path / "02-new-patient-scheduling"


async def test_campaign_pauses_between_calls_not_before_the_first(tmp_path, planned, monkeypatch):
    pauses = []

    async def sleep(seconds):
        pauses.append(seconds)

    monkeypatch.setattr(dialer.asyncio, "sleep", sleep)
    await dialer.run_campaign(planned[:3], FakeCalls(tmp_path, "ok", "ok", "ok"), tmp_path)
    assert pauses == [dialer.CAMPAIGN_PAUSE_S] * 2


async def test_one_failure_does_not_stop_the_campaign(tmp_path, planned):
    calls = FakeCalls(tmp_path, "ok", "failed", "ok", "failed", "ok")
    results = await campaign(tmp_path, planned, calls)
    assert [r.ok for r in results] == [True, False, True, False, True]


async def test_two_failures_in_a_row_stop_the_campaign(tmp_path, planned):
    calls = FakeCalls(tmp_path, "ok", "failed", "failed", "ok", "ok")
    results = await campaign(tmp_path, planned, calls)
    assert [r.call.scenario for r in results] == [s.id for s in planned[:3]]
    assert len(calls.placed) == 3


async def test_a_call_that_raises_counts_as_a_failure(tmp_path, planned):
    calls = FakeCalls(tmp_path, DialerError("request to LiveKit failed: 503"), "ok", "ok")
    results = await campaign(tmp_path, planned[:3], calls)
    assert results[0].error == "request to LiveKit failed: 503"
    assert results[0].out_dir == tmp_path / f"01-{planned[0].id}"
    assert [r.ok for r in results] == [False, True, True]


async def test_a_call_that_left_no_directory_frees_its_id(tmp_path, planned):
    calls = FakeCalls(tmp_path, "no-dir", "ok")
    await campaign(tmp_path, planned[:2], calls)
    assert [call_id for _, call_id in calls.placed] == ["01", "01"]


async def test_a_dead_worker_ends_the_campaign_at_once(tmp_path, planned):
    calls = FakeCalls(tmp_path, "ok", WorkerExited("the worker exited with code 1"), "ok")
    seen = []
    with pytest.raises(WorkerExited):
        await campaign(tmp_path, planned, calls, on_result=seen.append)
    assert len(seen) == 1 and len(calls.placed) == 2
