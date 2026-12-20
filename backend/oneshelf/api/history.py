"""E93-E95 reading history, stats and the history setting (P5-4). Per profile; reads write nothing (P-7)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from oneshelf.api import schemas
from oneshelf.api.deps import get_conn, get_corrections, get_history, require_profile
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.history import service, stats
from oneshelf.history.types import HistorySink
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults

router = APIRouter(tags=["history"])

Conn = Annotated[LazyConnection, Depends(get_conn)]
Me = Annotated[ProfileRow, Depends(require_profile)]
Sink = Annotated[HistorySink, Depends(get_history)]
Corrections = Annotated[CorrectionStore, Depends(get_corrections)]


@router.get("/history", response_model=schemas.HistoryPage)
def list_history(
    conn: Conn,
    me: Me,
    sink: Sink,
    store: Corrections,
    before: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=defaults.HISTORY_PAGE_MAX)] = defaults.HISTORY_PAGE_DEFAULT,
) -> schemas.HistoryPage:
    return service.list_page(conn, sink, store, me.id, before, limit)


@router.delete("/history", status_code=204)
def clear_history(
    conn: Conn, me: Me, sink: Sink, work_id: Annotated[str | None, Query(max_length=64)] = None
) -> Response:
    service.clear(conn, sink, me.id, work_id)
    return Response(status_code=204)


# fixed paths before the id route, so "stats" and "settings" are never read as a session id
@router.get("/history/stats", response_model=schemas.ReadingStats)
def history_stats(
    conn: Conn,
    me: Me,
    sink: Sink,
    store: Corrections,
    range: Annotated[str, Query()] = "30d",  # noqa: A002  (the query parameter's contract name)
    tz: Annotated[str, Query(max_length=64)] = "UTC",
) -> schemas.ReadingStats:
    if range not in defaults.STATS_RANGES:
        raise ApiError(422, "VALIDATION_FAILED", "unknown range")
    try:
        zone = stats.parse_zone(tz)
    except ValueError as e:
        raise ApiError(422, "VALIDATION_FAILED", "unknown time zone") from e
    return service.reading_stats(conn, sink, store, me.id, range, zone)


@router.get("/history/settings", response_model=schemas.HistorySettings)
def get_history_settings(conn: Conn, me: Me) -> schemas.HistorySettings:
    return service.get_settings(conn, me.id)


@router.put("/history/settings", response_model=schemas.HistorySettings)
def put_history_settings(
    body: schemas.HistorySettings, conn: Conn, me: Me, sink: Sink
) -> schemas.HistorySettings:
    return service.put_settings(conn, sink, me.id, body.enabled)


@router.delete("/history/{session_id}", status_code=204)
def delete_history_entry(session_id: str, conn: Conn, me: Me, sink: Sink) -> Response:
    service.delete_one(conn, sink, me.id, session_id)
    return Response(status_code=204)
