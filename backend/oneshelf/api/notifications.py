"""E65-E67: notifications and the follow summary of the calling profile (P4-5; docs/plan/phase-4.md §4.3).

Reads (E65, E67) never write (F-5); E66 is the only write and is an explicit POST (O-26). Handlers stay thin."""

from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Depends, Query, Request

from oneshelf.api.deps import get_conn, get_corrections, require_profile
from oneshelf.api.schemas import (
    FollowSummary,
    Notification,
    NotificationPage,
    NotificationsRead,
    NotificationsReadResult,
    NotificationUnit,
    WorkNewUnits,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection, transaction
from oneshelf.events.types import Event
from oneshelf.follows import runtime
from oneshelf.library.catalog_read import cover_id_for
from oneshelf.notifications import notifications_repo as repo
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.settings_repo import allowed_ratings, get_hidden_sources
from oneshelf.settings import defaults

router = APIRouter()


def _bad_cursor() -> ApiError:
    return ApiError(422, "VALIDATION_FAILED", "invalid cursor")


def _encode(created_at: str, nid: str) -> str:
    return base64.urlsafe_b64encode(f"{created_at}|{nid}".encode()).decode().rstrip("=")


def _decode(cursor: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        created_at, nid = raw.split("|", 1)
        clock.from_iso(created_at)
    except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
        raise _bad_cursor() from exc
    if not nid:
        raise _bad_cursor()
    return created_at, nid


def _units(conn: LazyConnection, ids: tuple[str, ...]) -> list[NotificationUnit]:
    return [
        NotificationUnit(unit_id=uid, number=number, title=title)
        for uid, number, title in repo.unit_previews(conn, ids)
    ]


@router.get("/notifications", response_model=NotificationPage)
def list_notifications(
    before: str | None = None,
    limit: int = Query(defaults.NOTIFICATIONS_PAGE_DEFAULT, ge=1, le=defaults.NOTIFICATIONS_PAGE_MAX),
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
    corrections: CorrectionStore = Depends(get_corrections),
) -> NotificationPage:
    cursor = _decode(before) if before else None
    allowed = allowed_ratings(conn, me.id, "mangadex")
    hidden = get_hidden_sources(conn, me.id)
    rows = repo.page(conn, me.id, before=cursor, limit=limit, allowed=allowed, hidden=hidden)
    page = rows[:limit]
    corr = corrections.for_profile(
        conn, me.id
    )  # phase 5: the viewer's corrected title (E96), not the source's
    items = [
        Notification(
            id=r.id,
            kind="release",
            work_id=r.work_id,
            work_title=c.title if (c := corr.get(r.work_id)) and c.title else r.work_title,
            cover_id=cover_id_for(r.source_id, r.cover_url) if r.cover_url else None,
            track_id=r.track_id,
            source_id=r.source_id,
            language=r.language,
            unit_count=r.unit_count,
            units=_units(conn, r.unit_ids[: defaults.NOTIFY_PREVIEW_UNITS]),
            created_at=r.created_at,
            read=r.read,
        )
        for r in page
    ]
    next_before = _encode(page[-1].created_at, page[-1].id) if len(rows) > limit else None
    return NotificationPage(
        items=items,
        unread=repo.unread_count(conn, me.id, allowed=allowed, hidden=hidden),
        next_before=next_before,
    )


@router.post("/notifications/read", response_model=NotificationsReadResult)
def mark_read(
    body: NotificationsRead,
    request: Request,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> NotificationsReadResult:
    now = clock.now_iso()
    with transaction(conn):
        if body.ids is not None:
            repo.mark_read_ids(conn, me.id, body.ids, now=now)
        elif body.work_id is not None:
            repo.mark_read_work(conn, me.id, body.work_id, now=now)
        else:
            repo.mark_read_all(conn, me.id, now=now)
    unread = repo.unread_count(
        conn, me.id, allowed=allowed_ratings(conn, me.id, "mangadex"), hidden=get_hidden_sources(conn, me.id)
    )
    runtime.get_publisher(request).publish(me.id, Event("notifications_read", {"unread": unread}))
    return NotificationsReadResult(unread=unread)  # the E66 contract is {unread} (review L1)


@router.get("/follows/summary", response_model=FollowSummary)
def follow_summary(
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> FollowSummary:
    allowed = allowed_ratings(conn, me.id, "mangadex")
    hidden = get_hidden_sources(conn, me.id)
    summary = repo.unread_summary(conn, me.id, allowed=allowed, hidden=hidden)
    return FollowSummary(
        unread=sum(notes for notes, _ in summary.values()),
        works=[WorkNewUnits(work_id=w, new_units=units) for w, (_, units) in summary.items()],
    )
