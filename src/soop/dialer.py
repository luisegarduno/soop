"""Placing a call: the dispatch that starts a job, the SIP request the job sends, and the waits.

`soop call` and `soop dial` run on the caller's side of LiveKit: they create an explicit dispatch
for the worker's agent name and then watch the room until the call is over. The job, inside the
worker, builds the SIP request with `sip_request()`, which can only ever address the test line.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from livekit import api

from . import config

CALLEE_IDENTITY = "callee"  # the SIP participant (the clinic's phone agent) in the call's room
RINGING_TIMEOUT_S = 30  # give up on a line that does not answer
DIAL_TIMEOUT_S = 45  # the CreateSIPParticipant request outlasts the ringing window
ROOM_APPEAR_GRACE_S = 15.0  # a room not listed yet is still being created, not already gone
POLL_INTERVAL_S = 2.0

_CALL_ID = re.compile(r"[0-9]{2,}")
_CALL_DIR = re.compile(r"(?P<call_id>[0-9]{2,})-[a-z0-9-]+")


class DialerError(RuntimeError):
    """The call could not be dispatched, did not end in time, or left no artifacts."""


class CallOverrun(DialerError):
    """The call's room is still open after the time the call was allowed."""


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


def next_call_id(recordings_dir: Path) -> str:
    """The next free call id: one past the highest NN of any call directory, at least "01".

    Call ids are chronological across the whole project, whatever scenario runs. Directories
    one level down (such as recordings/early/NN-...) count too, so an id is never reused.
    """
    highest = 0
    for directory in _call_dirs(recordings_dir):
        highest = max(highest, int(_CALL_DIR.fullmatch(directory.name)["call_id"]))
    return f"{highest + 1:02d}"


def call_id_taken(recordings_dir: Path, call_id: str) -> Path | None:
    """The existing directory that already uses `call_id`, if any."""
    for directory in _call_dirs(recordings_dir):
        if int(_CALL_DIR.fullmatch(directory.name)["call_id"]) == int(call_id):
            return directory
    return None


def _call_dirs(recordings_dir: Path) -> list[Path]:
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
    return found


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
