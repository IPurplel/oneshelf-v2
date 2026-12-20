"""Tag service (E85-E87): by name key per profile, op-id replay, caps, one-transaction work tag sets."""

from __future__ import annotations

from typing import Any

from oneshelf.api import schemas
from oneshelf.core import clock, ids
from oneshelf.core.errors import ApiError
from oneshelf.core.text import normalize_key
from oneshelf.db.connection import transaction
from oneshelf.organise import tags_repo, visibility
from oneshelf.settings import defaults


def _tag(row: tags_repo.TagRow) -> schemas.Tag:
    return schemas.Tag(id=row.id, name=row.name, work_count=row.work_count)


def _rows(conn: Any, profile_id: str, tag_id: str | None = None) -> list[tags_repo.TagRow]:
    sql, args = visibility.for_profile(conn, profile_id).sql("w")
    return tags_repo.list_with_counts(conn, profile_id, sql, args, tag_id=tag_id)


def _one(conn: Any, profile_id: str, tag_id: str) -> schemas.Tag:
    rows = _rows(conn, profile_id, tag_id)
    if not rows:
        raise ApiError(404, "NOT_FOUND", "tag not found")
    return _tag(rows[0])


def _name_taken() -> ApiError:
    return ApiError(409, "NAME_TAKEN", "a tag with this name already exists")


def _limit() -> ApiError:
    return ApiError(409, "LIMIT_REACHED", f"at most {defaults.TAGS_MAX} tags")


def list_tags(conn: Any, profile_id: str) -> schemas.TagList:
    return schemas.TagList(items=[_tag(r) for r in _rows(conn, profile_id)])


def create(conn: Any, profile_id: str, body: schemas.TagCreate) -> tuple[schemas.Tag, bool]:
    """(tag, created). A replayed op_id answers the first row whatever the body says (API-REL-001)."""
    with transaction(conn):
        first = tags_repo.id_by_op(conn, profile_id, body.op_id)
        if first is not None:
            return _one(conn, profile_id, first), False
        key = normalize_key(body.name)
        if tags_repo.id_by_key(conn, profile_id, key) is not None:
            raise _name_taken()
        if tags_repo.count(conn, profile_id) >= defaults.TAGS_MAX:
            raise _limit()
        tag_id = ids.new_id()
        tags_repo.insert(conn, profile_id, tag_id, body.name, key, body.op_id, clock.now_iso())
        return _one(conn, profile_id, tag_id), True


def rename(conn: Any, profile_id: str, tag_id: str, body: schemas.TagPatch) -> schemas.Tag:
    with transaction(conn):
        if not tags_repo.exists(conn, profile_id, tag_id):
            raise ApiError(404, "NOT_FOUND", "tag not found")
        key = normalize_key(body.name)
        clash = tags_repo.id_by_key(conn, profile_id, key)
        if clash is not None and clash != tag_id:
            raise _name_taken()
        tags_repo.rename(conn, profile_id, tag_id, body.name, key, clock.now_iso())
        return _one(conn, profile_id, tag_id)


def delete(conn: Any, profile_id: str, tag_id: str) -> None:
    with transaction(conn):
        if not tags_repo.delete(conn, profile_id, tag_id):
            raise ApiError(404, "NOT_FOUND", "tag not found")


def of_work(conn: Any, profile_id: str, work_id: str) -> schemas.WorkTags:
    visibility.require_work(conn, profile_id, work_id)
    return _work_tags(conn, profile_id, work_id)


def _work_tags(conn: Any, profile_id: str, work_id: str) -> schemas.WorkTags:
    mine = set(tags_repo.tag_ids_of_work(conn, profile_id, work_id))
    return schemas.WorkTags(work_id=work_id, tags=[_tag(r) for r in _rows(conn, profile_id) if r.id in mine])


def set_work_tags(conn: Any, profile_id: str, work_id: str, body: schemas.WorkTagsWrite) -> schemas.WorkTags:
    visibility.require_work(conn, profile_id, work_id)
    with transaction(conn):
        now = clock.now_iso()
        wanted: set[str] = set()
        total = tags_repo.count(conn, profile_id)
        for name in body.names:
            key = normalize_key(name)
            tag_id = tags_repo.id_by_key(conn, profile_id, key)
            if tag_id is None:
                if total >= defaults.TAGS_MAX:
                    raise _limit()
                tag_id = ids.new_id()
                tags_repo.insert(conn, profile_id, tag_id, name, key, None, now)
                total += 1
            wanted.add(tag_id)
        current = set(tags_repo.tag_ids_of_work(conn, profile_id, work_id))
        for tag_id in current - wanted:
            tags_repo.unlink(conn, profile_id, tag_id, work_id)
        for tag_id in wanted - current:
            tags_repo.link(conn, profile_id, tag_id, work_id, now)
        return _work_tags(conn, profile_id, work_id)
