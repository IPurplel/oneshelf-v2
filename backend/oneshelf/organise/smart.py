"""Smart shelves (E97-E99): saved filters evaluated against the profile's library on demand (P5-6).

A shelf stores its definition (``SmartQuery``), never a result. Evaluation is read-only (P-7): visibility (content
filter and hidden sources, P-9) applies to every candidate, ids of deleted tags/collections are dropped (a tags/collections filter left with no id matches nothing), the text
filter matches the *corrected* title key or the creator, and results are capped at ``SMART_SHELF_ITEMS_MAX``.

State definitions: ``completed`` = shelf ``completed_at`` set; ``reading`` = progress rows and not completed;
``unread`` = no progress rows and not completed. Sorts: ``recent`` (latest of progress and shelf activity, newest
first), ``title`` (corrected key, A-Z), ``added`` (earliest of shelf/collection/tag add, newest first),
``progress`` (read units / total units, furthest first).
"""

from __future__ import annotations

import sqlite3
from typing import Any

from oneshelf.api.schemas import (
    ShelfEntry,
    ShelfProgress,
    SmartQuery,
    SmartShelf,
    SmartShelfCreate,
    SmartShelfItem,
    SmartShelfItems,
    SmartShelfPatch,
    WorkSummary,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.core.ids import new_id
from oneshelf.core.text import normalize_key
from oneshelf.db.connection import transaction
from oneshelf.organise import smart_repo, visibility
from oneshelf.organise.corrections import CorrectionStore, overlay_summary
from oneshelf.organise.smart_repo import SmartShelfRow
from oneshelf.settings import defaults


def _out(row: SmartShelfRow) -> SmartShelf:
    return SmartShelf(
        id=row.id,
        name=row.name,
        query=SmartQuery.model_validate_json(row.query_json),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _require(conn: Any, profile_id: str, shelf_id: str) -> SmartShelfRow:
    row = smart_repo.get(conn, profile_id, shelf_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "smart shelf not found")
    return row


def list_shelves(conn: Any, profile_id: str) -> list[SmartShelf]:
    return [_out(r) for r in smart_repo.list_shelves(conn, profile_id)]


def get(conn: Any, profile_id: str, shelf_id: str) -> SmartShelf:
    return _out(_require(conn, profile_id, shelf_id))


def create(conn: Any, profile_id: str, body: SmartShelfCreate) -> tuple[SmartShelf, bool]:
    """(shelf, created). A replayed op_id returns the first row whatever the new body says (API-REL-001)."""
    key = normalize_key(body.name)
    try:
        with transaction(conn):
            first = smart_repo.get_by_op(conn, profile_id, body.op_id)
            if first is not None:
                return _out(first), False
            if smart_repo.key_taken(conn, profile_id, key):
                raise ApiError(409, "NAME_TAKEN", "a smart shelf with this name exists")
            if smart_repo.count(conn, profile_id) >= defaults.SMART_SHELVES_MAX:
                raise ApiError(409, "LIMIT_REACHED", "too many smart shelves")
            shelf_id = new_id()
            smart_repo.insert(
                conn,
                profile_id,
                shelf_id=shelf_id,
                op_id=body.op_id,
                name=body.name,
                name_key=key,
                query_json=body.query.model_dump_json(),
                now=clock.now_iso(),
            )
    except sqlite3.IntegrityError as exc:  # a concurrent identical request won the unique index
        first = smart_repo.get_by_op(conn, profile_id, body.op_id)
        if first is not None:
            return _out(first), False
        raise ApiError(409, "NAME_TAKEN", "a smart shelf with this name exists") from exc
    return _out(_require(conn, profile_id, shelf_id)), True


def patch(conn: Any, profile_id: str, shelf_id: str, body: SmartShelfPatch) -> SmartShelf:
    with transaction(conn):
        _require(conn, profile_id, shelf_id)
        key = None if body.name is None else normalize_key(body.name)
        if key is not None and smart_repo.key_taken(conn, profile_id, key, except_id=shelf_id):
            raise ApiError(409, "NAME_TAKEN", "a smart shelf with this name exists")
        smart_repo.update(
            conn,
            profile_id,
            shelf_id,
            name=body.name,
            name_key=key,
            query_json=None if body.query is None else body.query.model_dump_json(),
            now=clock.now_iso(),
        )
    return _out(_require(conn, profile_id, shelf_id))


def delete(conn: Any, profile_id: str, shelf_id: str) -> None:
    with transaction(conn):
        if not smart_repo.delete(conn, profile_id, shelf_id):
            raise ApiError(404, "NOT_FOUND", "smart shelf not found")


def reorder(conn: Any, profile_id: str, ids: list[str]) -> list[SmartShelf]:
    with transaction(conn):
        current = [r.id for r in smart_repo.list_shelves(conn, profile_id)]
        if sorted(current) != sorted(ids):
            raise ApiError(409, "EDIT_CONFLICT", "the order does not match the current smart shelves")
        smart_repo.write_order(conn, profile_id, ids)
    return list_shelves(conn, profile_id)


# ---- evaluation ---------------------------------------------------------------------------------------------------------
def _resolve(conn: Any, profile_id: str, q: SmartQuery, hidden: frozenset[str]) -> smart_repo.Filters | None:
    """The query with unknown ids dropped; None when it can match nothing (every id of a filter gone, or only hidden sources)."""
    sources = tuple(s for s in q.sources if s not in hidden)
    if q.sources and not sources:
        return None
    tags_all = smart_repo.existing_ids(conn, profile_id, "tags", q.tags_all)
    tags_any = smart_repo.existing_ids(conn, profile_id, "tags", q.tags_any)
    collections_any = smart_repo.existing_ids(conn, profile_id, "collections", q.collections_any)
    # A filter whose every id is gone (deleted or foreign) matches nothing, like sources. ``tags_none`` excludes, so
    # with every id gone it excludes nothing and imposes no restriction.
    if (
        (q.tags_all and not tags_all)
        or (q.tags_any and not tags_any)
        or (q.collections_any and not collections_any)
    ):
        return None
    return smart_repo.Filters(
        on_shelf=q.on_shelf,
        states=tuple(q.states),
        favorite=q.favorite,
        tags_all=tuple(tags_all),
        tags_any=tuple(tags_any),
        tags_none=tuple(smart_repo.existing_ids(conn, profile_id, "tags", q.tags_none)),
        collections_any=tuple(collections_any),
        sources=sources,
        content_types=tuple(q.content_types),
        has_note=q.has_note,
        has_annotations=q.has_annotations,
    )


def evaluate(
    conn: Any,
    store: CorrectionStore,
    profile_id: str,
    q: SmartQuery,
    smart_shelf_id: str | None,
    limit: int | None = None,
) -> SmartShelfItems:
    """Read-only: no write, no commit. ``limit`` = only the first works; ``total`` still counts every one."""
    vis = visibility.for_profile(conn, profile_id)
    filters = _resolve(conn, profile_id, q, vis.hidden)
    if filters is None:
        return SmartShelfItems(smart_shelf_id=smart_shelf_id, items=[])
    found = smart_repo.candidates(conn, profile_id, filters, visibility=vis.sql("w"), sort=q.sort)
    needle = normalize_key(q.text)
    if needle:
        found = [
            c
            for c in found
            if needle in c.title_key or (c.creator is not None and needle in normalize_key(c.creator))
        ]
    found.sort(key=lambda c: c.work_id)  # stable tie-break for every sort
    if q.sort == "title":
        found.sort(key=lambda c: str(c.sort_value))
    elif q.sort == "added":
        found.sort(key=lambda c: "" if c.sort_value == "~" else str(c.sort_value), reverse=True)
    else:  # recent, progress: newest / furthest first
        found.sort(key=lambda c: c.sort_value, reverse=True)
    cap = defaults.SMART_SHELF_ITEMS_MAX
    truncated = len(found) > cap
    ids = [c.work_id for c in found[: min(cap, limit or cap)]]
    rows = smart_repo.rows_for(conn, profile_id, ids)
    corr = store.for_profile(conn, profile_id)
    items: list[SmartShelfItem] = []
    for wid in ids:
        r = rows.get(wid)
        if r is None:
            continue
        summary = WorkSummary(
            id=wid,
            title=r.title,
            content_type=r.content_type,
            creator=r.creator,
            cover_id=r.cover_id,
        )
        e = r.entry
        items.append(
            SmartShelfItem(
                work=overlay_summary(summary, corr.get(wid)),
                entry=None
                if e is None
                else ShelfEntry(
                    work_id=e.work_id,
                    added_at=e.added_at,
                    updated_at=e.updated_at,
                    is_favorite=e.is_favorite,
                    completed_at=e.completed_at,
                ),
                progress=ShelfProgress(
                    last_unit_id=r.last_unit_id,
                    last_read_at=r.last_read_at,
                    read_units=r.read_units,
                    total_units=r.total_units,
                ),
            )
        )
    return SmartShelfItems(
        smart_shelf_id=smart_shelf_id, items=items, truncated=truncated, total=min(len(found), cap)
    )


def items(
    conn: Any, store: CorrectionStore, profile_id: str, shelf_id: str, limit: int | None = None
) -> SmartShelfItems:
    row = _require(conn, profile_id, shelf_id)
    return evaluate(conn, store, profile_id, SmartQuery.model_validate_json(row.query_json), shelf_id, limit)
