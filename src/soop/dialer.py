"""Placing calls: the dispatch that starts a job, the SIP request the job sends, the waits, and
the campaign that places one call per scenario.

`soop call`, `soop dial` and `soop campaign` run on the caller's side of LiveKit: they create an
explicit dispatch for the worker's agent name and then watch the room until the call is over.
The job, inside the worker, builds the SIP request with `sip_request()`, which can only ever
address the test line.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from livekit import api

from . import config
from .scenarios import Scenario

CALLEE_IDENTITY = "callee"  # the SIP participant (the clinic's phone agent) in the call's room
RINGING_TIMEOUT_S = 30  # give up on a line that does not answer
DIAL_TIMEOUT_S = 45  # the CreateSIPParticipant request outlasts the ringing window
ROOM_APPEAR_GRACE_S = 15.0  # a room not listed yet is still being created, not already gone
POLL_INTERVAL_S = 2.0
CAMPAIGN_PAUSE_S = 5.0  # between one call's end and the next dial
CAMPAIGN_MAX_FAILURES_IN_A_ROW = 2  # one failure (an unanswered ring) does not stop a campaign

_CALL_ID = re.compile(r"[0-9]{2,}")
_CALL_DIR = re.compile(r"(?P<call_id>[0-9]{2,})-[a-z0-9-]+")


class DialerError(RuntimeError):
    """The call could not be dispatched, did not end in time, or left no artifacts."""


class CallOverrun(DialerError):
    """The call's room is still open after the time the call was allowed."""


class WorkerExited(DialerError):
    """The worker process died: no further call can be placed through it."""


@dataclass(frozen=True)
class CallSpec:
    """One call: which scenario plays, and its chronological id ("01", "02", ...)."""

    scenario: str
    call_id: str

    def __post_init__(self) -> None:
        if not _CALL_ID.fullmatch(self.call_id):
            raise ValueError(f"call id must be two or more digits, got {self.call_id!r}")

    @property
    def room(self) -> str:
        return f"soop-{self.call_id}-{self.scenario}"

    @property
    def dir_name(self) -> str:
        """The call's directory under recordings/."""
        return f"{self.call_id}-{self.scenario}"

    def metadata(self) -> str:
        """The dispatch metadata the job reads back with `from_metadata`."""
        return json.dumps({"scenario": self.scenario, "call_id": self.call_id})

    @classmethod
    def from_metadata(cls, metadata: str) -> CallSpec:
        try:
            data = json.loads(metadata or "{}")
            return cls(scenario=str(data["scenario"]), call_id=str(data["call_id"]))
        except (ValueError, KeyError, TypeError) as e:
            raise ValueError(f"job metadata is not a soop call: {metadata!r}") from e


@dataclass(frozen=True)
class CallResult:
    """How a placed call went, as read back from its directory under recordings/."""

    call: CallSpec
    out_dir: Path
    duration_s: float | None = None
    close_reason: str | None = None
    turns: int | None = None  # patient replies
    error: str | None = None  # why the call failed: no artifacts, not answered, no audio

    @property
    def ok(self) -> bool:
        return self.error is None


def next_call_id(recordings_dir: Path) -> str:
    """The next free call id: one past the highest NN of any call directory, at least "01".

    Call ids are chronological across the whole project, whatever scenario runs. Directories
    one level down (such as recordings/early/NN-...) count too, so an id is never reused.
    """
    found = call_dirs(recordings_dir)
    return f"{(call_number(found[-1]) if found else 0) + 1:02d}"


def call_id_taken(recordings_dir: Path, call_id: str) -> Path | None:
    """The existing directory that already uses `call_id`, if any."""
    for directory in call_dirs(recordings_dir):
        if call_number(directory) == int(call_id):
            return directory
    return None


def call_dirs(recordings_dir: Path) -> list[Path]:
    """Every call directory, in call order: recordings/NN-<scenario>/ and those one level down,
    such as recordings/early/NN-<scenario>/."""
    if not recordings_dir.is_dir():
        return []
    found = []
    for entry in recordings_dir.iterdir():
        if not entry.is_dir():
            continue
        if _CALL_DIR.fullmatch(entry.name):
            found.append(entry)
        else:  # a grouping directory such as early/
            found.extend(d for d in entry.iterdir() if d.is_dir() and _CALL_DIR.fullmatch(d.name))
    return sorted(found, key=call_number)


def call_number(directory: Path) -> int:
    """The NN of a call directory recordings/NN-<scenario>/, as a number."""
    return int(_CALL_DIR.fullmatch(directory.name)["call_id"])


def call_timeout_s(max_minutes: int) -> float:
    """How long the caller's side waits for a call to end: ringing, the cap, a spare minute."""
    return RINGING_TIMEOUT_S + max_minutes * 60 + 60


def sip_request(room: str, trunk_id: str, max_minutes: int) -> api.CreateSIPParticipantRequest:
    """The outbound call into `room`. The destination is always the test line; nothing else."""
    if not 1 <= max_minutes <= config.MAX_CALL_MINUTES:
        raise ValueError(f"max_minutes must be from 1 to {config.MAX_CALL_MINUTES}")
    request = api.CreateSIPParticipantRequest(
        room_name=room,
        sip_trunk_id=trunk_id,
        sip_call_to=config.assert_dialable(config.TEST_LINE),
        participant_identity=CALLEE_IDENTITY,
        wait_until_answered=True,
    )
    request.ringing_timeout.FromSeconds(RINGING_TIMEOUT_S)
    request.max_call_duration.FromSeconds(max_minutes * 60)
    return request


# --- The caller's side: LiveKit server API ---


async def create_dispatch(lkapi: api.LiveKitAPI, agent_name: str, call: CallSpec) -> str:
    """Ask LiveKit to start a job for `agent_name` in the call's room; returns the room name."""
    await lkapi.agent_dispatch.create_dispatch(
        api.CreateAgentDispatchRequest(
            agent_name=agent_name, room=call.room, metadata=call.metadata()
        )
    )
    return call.room


async def room_exists(lkapi: api.LiveKitAPI, room: str) -> bool:
    listed = await lkapi.room.list_rooms(api.ListRoomsRequest(names=[room]))
    return any(r.name == room for r in listed.rooms)


async def wait_for_room_to_close(
    lkapi: api.LiveKitAPI,
    room: str,
    timeout: float,
    *,
    guard: Callable[[], None] | None = None,
    finished: Callable[[], bool] | None = None,
) -> None:
    """Return once `room` is gone; raise `CallOverrun` if it still exists after `timeout`.

    The job deletes the room when the session closes (end_call, a hangup, a failed dial), so
    a vanished room means the call is over. `finished` ends the wait early even though the room
    is still open, for example once the job has written its report after crashing (a crashed job
    deletes nothing). `guard` runs on every poll and may raise to stop waiting, for example when
    the worker process has died.
    """
    started = time.monotonic()
    seen = False
    while True:
        if guard is not None:
            guard()
        if finished is not None and finished():
            return
        if await room_exists(lkapi, room):
            seen = True
        elif seen or time.monotonic() - started > ROOM_APPEAR_GRACE_S:
            return
        if time.monotonic() - started > timeout:
            raise CallOverrun(f"room {room} still open after {timeout:.0f} s")
        await asyncio.sleep(POLL_INTERVAL_S)


async def hang_up(lkapi: api.LiveKitAPI, room: str) -> None:
    """End the call by deleting its room, which disconnects the SIP participant."""
    try:
        await lkapi.room.delete_room(api.DeleteRoomRequest(room=room))
    except api.ServerError as e:
        if e.code != api.ServerErrorCode.NOT_FOUND:
            raise


async def wait_for_file(
    path: Path, timeout: float, *, guard: Callable[[], None] | None = None
) -> None:
    """Wait for the job to write `path` (report.json is written last, so it marks completion)."""
    deadline = time.monotonic() + timeout
    while not path.exists():
        if guard is not None:
            guard()
        if time.monotonic() > deadline:
            raise DialerError(f"{path} did not appear within {timeout:.0f} s")
        await asyncio.sleep(0.5)


# --- The campaign ---

PlaceCall = Callable[[Scenario, CallSpec], Awaitable[CallResult]]


async def run_campaign(
    planned: Sequence[Scenario],
    place: PlaceCall,
    recordings_dir: Path,
    *,
    pause_s: float = CAMPAIGN_PAUSE_S,
    on_result: Callable[[CallResult], None] | None = None,
) -> list[CallResult]:
    """Place one call per scenario, in order and one at a time, through `place`.

    Each call takes the next free call id, so ids stay chronological. A call that raises
    `DialerError` or leaves no complete artifacts counts as failed; the campaign stops after
    `CAMPAIGN_MAX_FAILURES_IN_A_ROW` failures in a row and returns the calls placed so far.
    `WorkerExited` (and Ctrl+C) end it at once, since no later call could go through.
    """
    results: list[CallResult] = []
    failures_in_a_row = 0
    for scenario in planned:
        if results:
            await asyncio.sleep(pause_s)
        call = CallSpec(scenario.id, next_call_id(recordings_dir))
        try:
            result = await place(scenario, call)
        except WorkerExited:
            raise
        except DialerError as e:
            result = CallResult(call, recordings_dir / call.dir_name, error=str(e))
        results.append(result)
        if on_result is not None:
            on_result(result)
        failures_in_a_row = 0 if result.ok else failures_in_a_row + 1
        if failures_in_a_row >= CAMPAIGN_MAX_FAILURES_IN_A_ROW:
            break
    return results
