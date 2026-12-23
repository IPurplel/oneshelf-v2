"""E68: GET /api/events, the per-profile server-sent event stream (P4-6; docs/plan/phase-4.md §4.3).

Read only: no database write, not even session activity beyond the one touch of the connecting request (F-5).
Handlers stay thin; the bus lives in ``events/bus.py``."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from anyio import to_thread
from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse

from oneshelf.api.deps import SESSION_COOKIE, get_config, get_conn, get_sessions, require_profile
from oneshelf.db.connection import LazyConnection, connect
from oneshelf.events.bus import EventBus, Frame
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.session_repo import hash_token, load_session
from oneshelf.settings import defaults

router = APIRouter()


def _frame_text(frame: Frame) -> str:
    data = json.dumps({"type": frame.event.type, **frame.event.data}, separators=(",", ":"))
    return f"id: {frame.id}\nevent: {frame.event.type}\ndata: {data}\n\n"


def _parse_last_id(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _session_still_valid(request: Request, profile_id: str) -> bool:
    """Read-only re-check (a SELECT, never ``SessionStore.resolve``, which records activity)."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return False
    conn = connect(get_config(request).db_path)
    try:
        view = load_session(conn, hash_token(token))
    finally:
        conn.close()
    if view is None or view.profile is None or view.profile.id != profile_id:
        return False
    return get_sessions(request).is_unlocked(view)


@router.get("/events")
async def events(
    request: Request,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    last_event_id: str | None = Header(default=None),
) -> StreamingResponse:
    bus = request.app.state.events
    if not isinstance(bus, EventBus):  # NullPublisher: live updates are off
        bus = EventBus()
        bus.close()
    sub = bus.subscribe(me.id, _parse_last_id(last_event_id))
    conn.close()  # do not hold a connection for the life of the stream

    async def stream() -> AsyncIterator[str]:
        try:
            # the id makes a tab that never got an event name its place when it returns, so that it is told to
            # resync after a restart (a block without data sets the id and dispatches nothing)
            start = "" if sub.position is None else f"id: {sub.position}\n"
            yield f"retry: {defaults.EVENTS_RETRY_MS}\n{start}\n"
            while True:
                try:
                    frame = await asyncio.wait_for(sub.__anext__(), defaults.EVENTS_HEARTBEAT_S)
                except TimeoutError:
                    if not await to_thread.run_sync(_session_still_valid, request, me.id):
                        return
                    yield ": hb\n\n"
                    continue
                except StopAsyncIteration:
                    return
                yield _frame_text(frame)
        finally:
            sub.close()

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
