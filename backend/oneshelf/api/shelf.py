"""E13-E17: the profile's shelf. The profile always comes from the session, never from the client."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from oneshelf.api.deps import get_conn, require_profile
from oneshelf.api.schemas import (
    ShelfEntry,
    ShelfEntryState,
    ShelfItem,
    ShelfList,
    ShelfPatch,
    ShelfProgress,
    WorkSummary,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection, transaction
from oneshelf.library import shelf_repo
from oneshelf.library.catalog_read import rating_allowed
from oneshelf.library.shelf_repo import EntryRow
from oneshelf.profiles.models import ProfileRow
from oneshelf.profiles.settings_repo import allowed_ratings, get_hidden_sources
from oneshelf.settings import defaults

router = APIRouter()


def _entry(row: EntryRow) -> ShelfEntry:
    return ShelfEntry(
        work_id=row.work_id,
        added_at=row.added_at,
        updated_at=row.updated_at,
        is_favorite=row.is_favorite,
        completed_at=row.completed_at,
    )


def _not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "not found")


def _visible(conn: LazyConnection, profile_id: str, work_id: str) -> bool:
    return shelf_repo.work_visible(conn, work_id, get_hidden_sources(conn, profile_id))


@router.get("/shelf", response_model=ShelfList)
def list_shelf(
    view: Literal["all", "reading", "completed", "favorites"] = "all",
    q: str = Query("", max_length=100),
    sort: Literal["recent", "title", "added"] = "recent",
    limit: int | None = Query(None, ge=1, le=defaults.SHELF_LIMIT_MAX),
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> ShelfList:
    rows = shelf_repo.list_shelf(
        conn,
        me.id,
        view=view,
        q=q,
        sort=sort,
        allowed=allowed_ratings(conn, me.id, "mangadex"),
        hidden=get_hidden_sources(conn, me.id),
        limit=limit,
    )
    return ShelfList(
        items=[
            ShelfItem(
                work=WorkSummary(
                    id=r.entry.work_id,
                    title=r.title,
                    content_type=r.content_type,
                    creator=r.creator,
                    cover_id=r.cover_id,
                ),
                entry=_entry(r.entry),
                progress=ShelfProgress(
                    last_unit_id=r.last_unit_id,
                    last_read_at=r.last_read_at,
                    read_units=r.read_units,
                    total_units=r.total_units,
                ),
            )
            for r in rows
        ]
    )


@router.get("/shelf/{work_id}", response_model=ShelfEntryState)
def get_entry(
    work_id: str, me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> ShelfEntryState:
    if not shelf_repo.work_exists(conn, work_id) or not _visible(conn, me.id, work_id):
        raise _not_found()
    entry = shelf_repo.get_entry(conn, me.id, work_id)
    return ShelfEntryState(entry=_entry(entry) if entry else None)


@router.put("/shelf/{work_id}", response_model=ShelfEntry)
def put_entry(
    work_id: str,
    response: Response,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> ShelfEntry:
    exists, rating = shelf_repo.work_rating(conn, work_id)
    if (
        not exists
        or not rating_allowed(rating, allowed_ratings(conn, me.id, "mangadex"))
        or not _visible(conn, me.id, work_id)
    ):
        raise _not_found()  # a work outside the filter, or of a hidden source, cannot be added (4.5, O-8)
    with transaction(conn):
        created = shelf_repo.add_entry(conn, me.id, work_id, clock.now_iso())
    entry = shelf_repo.get_entry(conn, me.id, work_id)
    if entry is None:  # unreachable: inserted in the same request
        raise _not_found()
    response.status_code = 201 if created else 200
    return _entry(entry)


@router.patch("/shelf/{work_id}", response_model=ShelfEntry)
def patch_entry(
    work_id: str,
    patch: ShelfPatch,
    me: ProfileRow = Depends(require_profile),
    conn: LazyConnection = Depends(get_conn),
) -> ShelfEntry:
    if not _visible(conn, me.id, work_id):
        raise _not_found()  # a work of a hidden source does not exist for this profile (O-8)
    with transaction(conn):
        entry = shelf_repo.update_entry(
            conn, me.id, work_id, clock.now_iso(), is_favorite=patch.is_favorite, completed=patch.completed
        )
    if entry is None:
        raise _not_found()
    return _entry(entry)


@router.delete("/shelf/{work_id}", status_code=204)
def delete_entry(
    work_id: str, me: ProfileRow = Depends(require_profile), conn: LazyConnection = Depends(get_conn)
) -> Response:
    with transaction(conn):
        shelf_repo.remove_entry(conn, me.id, work_id)
    return Response(status_code=204)
