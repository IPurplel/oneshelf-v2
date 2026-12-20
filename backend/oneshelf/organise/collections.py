"""Collections service (P5-1, E80-E84): op-id replay, name keys, caps, the hidden-slot rule, corrections overlay.

Collections are per profile, multi-membership and manually ordered. A member the profile may no longer see is
hidden, never deleted: it is counted in ``hidden_count`` and keeps its slot when the visible members are reordered.
"""

from __future__ import annotations

from typing import Any

from oneshelf.api.schemas import (
    CollectionCreate,
    CollectionDetail,
    CollectionItem,
    CollectionList,
    CollectionPatch,
    CollectionSummary,
    ShelfProgress,
    WorkSummary,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.core.ids import new_id
from oneshelf.core.text import normalize_key
from oneshelf.db.connection import transaction
from oneshelf.organise import collections_repo as repo
from oneshelf.organise import visibility
from oneshelf.organise.collections_repo import CollectionRow
from oneshelf.organise.corrections import CorrectionStore, overlay_summaries
from oneshelf.settings import defaults


def _not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "collection not found")


def _require(conn: Any, profile_id: str, collection_id: str) -> CollectionRow:
    row = repo.get(conn, profile_id, collection_id)
    if row is None:
        raise _not_found()
    return row


def _summary(
    row: CollectionRow, count: int, covers: list[str], has_work: bool | None = None
) -> CollectionSummary:
    return CollectionSummary(
        id=row.id,
        name=row.name,
        description=row.description,
        item_count=count,
        cover_ids=covers[: defaults.COLLECTION_COVER_IDS],
        has_work=has_work,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _summary_one(conn: Any, profile_id: str, row: CollectionRow) -> CollectionSummary:
    sql, args = visibility.for_profile(conn, profile_id).sql("w")
    count = repo.visible_counts(conn, profile_id, sql, args).get(row.id, 0)
    covers = repo.visible_covers(conn, profile_id, sql, args, defaults.COLLECTION_COVER_IDS).get(row.id, [])
    return _summary(row, count, covers)


def list_collections(conn: Any, profile_id: str, work_id: str | None) -> CollectionList:
    if work_id is not None:
        visibility.require_work(conn, profile_id, work_id)
    sql, args = visibility.for_profile(conn, profile_id).sql("w")
    counts = repo.visible_counts(conn, profile_id, sql, args)
    covers = repo.visible_covers(conn, profile_id, sql, args, defaults.COLLECTION_COVER_IDS)
    holding = repo.collections_with_work(conn, profile_id, work_id) if work_id is not None else set()
    return CollectionList(
        items=[
            _summary(
                r,
                counts.get(r.id, 0),
                covers.get(r.id, []),
                (r.id in holding) if work_id is not None else None,
            )
            for r in repo.list_rows(conn, profile_id)
        ]
    )


def create(conn: Any, profile_id: str, body: CollectionCreate) -> tuple[CollectionSummary, bool]:
    """(summary, created). A replayed op_id answers the first row and writes nothing (API-REL-001)."""
    with transaction(conn):
        existing = repo.get_by_op(conn, profile_id, body.op_id)
        if existing is not None:
            return _summary_one(conn, profile_id, existing), False
        key = normalize_key(body.name)
        if repo.key_owner(conn, profile_id, key) is not None:
            raise ApiError(409, "NAME_TAKEN", "a collection with this name exists")
        if repo.count(conn, profile_id) >= defaults.COLLECTIONS_MAX:
            raise ApiError(409, "LIMIT_REACHED", "too many collections")
        cid = new_id()
        repo.insert(
            conn,
            profile_id,
            collection_id=cid,
            name=body.name,
            name_key=key,
            description=body.description,
            op_id=body.op_id,
            now=clock.now_iso(),
        )
    return _summary_one(conn, profile_id, _require(conn, profile_id, cid)), True


def patch(conn: Any, profile_id: str, collection_id: str, body: CollectionPatch) -> CollectionSummary:
    with transaction(conn):
        row = _require(conn, profile_id, collection_id)
        name = body.name if body.name is not None else row.name
        key = normalize_key(name)
        owner = repo.key_owner(conn, profile_id, key)
        if owner is not None and owner != collection_id:
            raise ApiError(409, "NAME_TAKEN", "a collection with this name exists")
        description = body.description if "description" in body.model_fields_set else row.description
        repo.update(
            conn,
            profile_id,
            collection_id,
            name=name,
            name_key=key,
            description=description,
            now=clock.now_iso(),
        )
    return _summary_one(conn, profile_id, _require(conn, profile_id, collection_id))


def delete(conn: Any, profile_id: str, collection_id: str) -> None:
    with transaction(conn):
        _require(conn, profile_id, collection_id)
        repo.delete(conn, profile_id, collection_id)


def reorder(conn: Any, profile_id: str, collection_ids: list[str]) -> CollectionList:
    with transaction(conn):
        current = [r.id for r in repo.list_rows(conn, profile_id)]
        if sorted(current) != sorted(collection_ids):
            raise ApiError(409, "EDIT_CONFLICT", "the order does not match the current collections")
        repo.set_order(conn, profile_id, collection_ids)
    return list_collections(conn, profile_id, None)


def detail(conn: Any, profile_id: str, collection_id: str, corrections: CorrectionStore) -> CollectionDetail:
    row = _require(conn, profile_id, collection_id)
    sql, args = visibility.for_profile(conn, profile_id).sql("w")
    members = repo.visible_members(conn, profile_id, collection_id, sql, args)
    total = repo.item_count(conn, profile_id, collection_id)
    summaries = overlay_summaries(
        corrections,
        conn,
        profile_id,
        [
            WorkSummary(
                id=m.work_id,
                title=m.title,
                content_type=m.content_type,
                creator=m.creator,
                cover_id=m.cover_id,
            )
            for m in members
        ],
    )
    items = [
        CollectionItem(
            work=s,
            added_at=m.added_at,
            on_shelf=m.on_shelf,
            progress=ShelfProgress(
                last_unit_id=m.last_unit_id,
                last_read_at=m.last_read_at,
                read_units=m.read_units,
                total_units=m.total_units,
            ),
        )
        for s, m in zip(summaries, members, strict=True)
    ]
    covers = [m.cover_id for m in members if m.cover_id is not None]
    base = _summary(row, len(members), covers)
    return CollectionDetail(**base.model_dump(), items=items, hidden_count=total - len(members))


def item_put(conn: Any, profile_id: str, collection_id: str, work_id: str) -> None:
    with transaction(conn):
        _require(conn, profile_id, collection_id)
        visibility.require_work(conn, profile_id, work_id)
        if repo.item_exists(conn, profile_id, collection_id, work_id):
            return
        if repo.item_count(conn, profile_id, collection_id) >= defaults.COLLECTION_ITEMS_MAX:
            raise ApiError(409, "LIMIT_REACHED", "the collection is full")
        now = clock.now_iso()
        repo.item_put(conn, profile_id, collection_id, work_id, now)
        repo.touch(conn, profile_id, collection_id, now)


def item_delete(conn: Any, profile_id: str, collection_id: str, work_id: str) -> None:
    with transaction(conn):
        _require(conn, profile_id, collection_id)
        if repo.item_delete(conn, profile_id, collection_id, work_id):
            repo.touch(conn, profile_id, collection_id, clock.now_iso())


def reorder_items(
    conn: Any, profile_id: str, collection_id: str, work_ids: list[str], corrections: CorrectionStore
) -> CollectionDetail:
    """The visible members are written, in the new order, into the slots visible members held (E84)."""
    with transaction(conn):
        _require(conn, profile_id, collection_id)
        sql, args = visibility.for_profile(conn, profile_id).sql("w")
        visible = repo.visible_member_ids(conn, profile_id, collection_id, sql, args)
        if sorted(visible) != sorted(work_ids):
            raise ApiError(409, "EDIT_CONFLICT", "the order does not match the current members")
        visible_set = set(visible)
        slots = sorted(
            pos for wid, pos in repo.item_slots(conn, profile_id, collection_id) if wid in visible_set
        )
        repo.set_item_positions(conn, profile_id, collection_id, dict(zip(work_ids, slots, strict=True)))
        repo.touch(conn, profile_id, collection_id, clock.now_iso())
    return detail(conn, profile_id, collection_id, corrections)
