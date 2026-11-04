"""The LiveKit worker: one job per call.

Started with the framework's thin runner, `python -m livekit.agents start src/soop/worker.py
--dev`, which imports this module and runs the module-level `server`. `soop call` spawns it as
a subprocess; `soop worker` runs it in the foreground. Each dispatch from `dialer.create_dispatch`
starts one job: start the session, dial the test line, let the clinic agent talk first, and
save the call to recordings/ when the session ends.
"""

from __future__ import annotations

import logging

from livekit import rtc
from livekit.agents import AgentServer, AgentSession, JobContext, RecordingOptions
from livekit.agents.voice import room_io

from . import artifacts, config, dialer, pipeline, scenarios
from .patient import PatientAgent

logger = logging.getLogger("soop.worker")

settings = config.load_settings()

# An explicit port, because dev mode would otherwise pick a random one: `soop call` polls
# GET / on it, which answers 503 until the worker has registered with LiveKit and 200 after.
server = AgentServer(
    ws_url=settings.livekit_url,
    api_key=settings.livekit_api_key,
    api_secret=settings.livekit_api_secret,
    port=settings.worker_port,
)

# Two-channel 48 kHz Ogg Opus; constant bit rate so players that estimate an Ogg file's length
# from its size (macOS Finder, QuickLook) show the right duration. Under 1 MB per three minutes.
RECORDING = RecordingOptions(audio=True, bit_rate=32_000, constant_bit_rate=True)


@server.rtc_session(agent_name=settings.agent_name, on_session_end=artifacts.save_call)
async def entrypoint(ctx: JobContext) -> None:
    call = dialer.CallSpec.from_metadata(ctx.job.metadata)
    scenario = scenarios.load(call.scenario)
    ctx.log_context_fields = {"call_id": call.call_id, "scenario": scenario.id}

    trunk_id = settings.sip_outbound_trunk_id
    if not trunk_id:
        _give_up(ctx, "SIP_OUTBOUND_TRUNK_ID is not set; see .env.example")
        return

    # RoomIO needs a connected room (its transcription output reads the local participant), so
    # connect first. The session still starts before the dial, so speech recognition is already
    # listening when the line answers and the first word of the greeting is captured. The
    # recording starts here too, which is what transcript offsets are measured against.
    await ctx.connect()
    session = pipeline.build_session(scenario, settings)
    await session.start(
        PatientAgent(scenario),
        room=ctx.room,
        record=RECORDING,
        room_options=room_io.RoomOptions(
            participant_identity=dialer.CALLEE_IDENTITY,
            delete_room_on_close=True,  # ends the call for the far side and tells `soop call`
        ),
    )
    _close_when_callee_leaves(ctx, session)

    request = dialer.sip_request(ctx.room.name, trunk_id, scenario.max_minutes)
    logger.info("dialing %s for call %s (%s)", request.sip_call_to, call.call_id, scenario.id)
    try:
        await ctx.api.sip.create_sip_participant(request, timeout=dialer.DIAL_TIMEOUT_S)
    except Exception as e:  # SipCallError (busy, no answer, ...), a timeout, a failed request
        # Not only api.ServerError: LiveKit's client re-raises some network failures as aiohttp's
        # own errors (ServerDisconnectedError), which are not OSErrors. Uncaught, they would end
        # the job with no dial_error and the call would count as placed. Cancellation, a
        # BaseException, still propagates.
        _give_up(ctx, f"call not placed: {e}")
        return
    logger.info("call %s answered", call.call_id)
    # The clinic agent speaks first; from here on it is the STT → LLM → TTS loop, and
    # PatientAgent's end_call tool or the clinic's hangup ends it.


def _close_when_callee_leaves(ctx: JobContext, session: AgentSession) -> None:
    """Close the session whenever the clinic's side leaves the room.

    RoomIO already does this for a normal hangup; this also covers the reasons it leaves alone
    (a trunk failure, the carrier enforcing max_call_duration), so a job never outlives its
    call. When RoomIO has already closed the session, `shutdown()` does nothing.
    """

    @ctx.room.on("participant_disconnected")
    def _on_participant_disconnected(participant: rtc.RemoteParticipant) -> None:
        if participant.identity == dialer.CALLEE_IDENTITY:
            session.shutdown(drain=False)


def _give_up(ctx: JobContext, reason: str) -> None:
    logger.warning(reason)
    ctx.tagger.fail(reason=reason)  # save_call writes it into report.json as call.dial_error
    ctx.shutdown(reason=reason)
