"""Bookmarks and highlights service (E89-E92, P5-3).

``sort_key`` places an annotation by its position in the unit (0-1). Creates are idempotent by ``op_id``
(API-REL-001); the op id is looked up before the cap, so a replay at the cap still answers the first row.
"""

from __future__ import annotations

from typing import Any

from pydantic import TypeAdapter

from oneshelf.api import schemas
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.organise import annotations_repo as repo
from oneshelf.organise import visibility
from oneshelf.settings import defaults

_LOCATOR = TypeAdapter(schemas.Locator)
_ANCHOR = TypeAdapter(schemas.HighlightAnchor)
_OFFSET_SCALE = 1e6


def _clamp(x: float) -> float:
    return min(1.0, max(0.0, x))


def bookmark_sort_key(locator: schemas.PagesLocator | schemas.EpubLocator) -> float:
    if isinstance(locator, schemas.PagesLocator):
        return _clamp(locator.page_index / locator.page_count)
    return _clamp((locator.spine_index + locator.progression) / locator.spine_count)


def highlight_sort_key(anchor: schemas.EpubTextAnchor | schemas.PageRegionAnchor) -> float:
    if isinstance(anchor, schemas.EpubTextAnchor):
        within = min(anchor.start, _OFFSET_SCALE) / _OFFSET_SCALE * 0.999
        return _clamp((anchor.spine_index + within) / anchor.spine_count)
    return _clamp((anchor.page_index + anchor.y * 0.999) / anchor.page_count)


def _bookmark(r: repo.BookmarkRow) -> schemas.Bookmark:
    return schemas.Bookmark(
        id=r.id,
        unit_id=r.unit_id,
        work_id=r.work_id,
        locator=_LOCATOR.validate_json(r.locator_json),
        label=r.label,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _highlight(r: repo.HighlightRow) -> schemas.Highlight:
    return schemas.Highlight(
        id=r.id,
        unit_id=r.unit_id,
        work_id=r.work_id,
        anchor=_ANCHOR.validate_json(r.anchor_json),
        note=r.note,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


def _limit(what: str, cap: int) -> ApiError:
    return ApiError(409, "LIMIT_REACHED", f"at most {cap} {what} per unit")


def create_bookmark(
    conn: Any, profile_id: str, unit_id: str, body: schemas.BookmarkCreate
) -> tuple[schemas.Bookmark, bool]:
    """(bookmark, created). The unit must be visible; the same op id answers the first row."""
    _unit, work_id = visibility.require_unit(conn, profile_id, unit_id)
    with transaction(conn):
        existing = repo.bookmark_by_op(conn, profile_id, body.op_id)
        if existing is not None:
            return _bookmark(existing), False
        if repo.count_bookmarks(conn, profile_id, unit_id) >= defaults.BOOKMARKS_PER_UNIT_MAX:
            raise _limit("bookmarks", defaults.BOOKMARKS_PER_UNIT_MAX)
        row = repo.insert_bookmark(
            conn,
            profile_id,
            op_id=body.op_id,
            unit_id=unit_id,
            work_id=work_id,
            locator_json=_LOCATOR.dump_json(body.locator).decode(),
            sort_key=bookmark_sort_key(body.locator),
            label=body.label,
        )
    return _bookmark(row), True


def create_highlight(
    conn: Any, profile_id: str, unit_id: str, body: schemas.HighlightCreate
) -> tuple[schemas.Highlight, bool]:
    _unit, work_id = visibility.require_unit(conn, profile_id, unit_id)
    with transaction(conn):
        existing = repo.highlight_by_op(conn, profile_id, body.op_id)
        if existing is not None:
            return _highlight(existing), False
        if repo.count_highlights(conn, profile_id, unit_id) >= defaults.HIGHLIGHTS_PER_UNIT_MAX:
            raise _limit("highlights", defaults.HIGHLIGHTS_PER_UNIT_MAX)
        quote = body.anchor.exact if isinstance(body.anchor, schemas.EpubTextAnchor) else None
        row = repo.insert_highlight(
            conn,
            profile_id,
            op_id=body.op_id,
            unit_id=unit_id,
            work_id=work_id,
            anchor_json=_ANCHOR.dump_json(body.anchor).decode(),
            sort_key=highlight_sort_key(body.anchor),
            quote=quote,
            note=body.note,
        )
    return _highlight(row), True


def _owned_bookmark(conn: Any, profile_id: str, bookmark_id: str) -> repo.BookmarkRow:
    row = repo.get_bookmark(conn, profile_id, bookmark_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "bookmark not found")
    visibility.require_unit(conn, profile_id, row.unit_id)  # a unit the profile may no longer see is gone
    return row


def _owned_highlight(conn: Any, profile_id: str, highlight_id: str) -> repo.HighlightRow:
    row = repo.get_highlight(conn, profile_id, highlight_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "highlight not found")
    visibility.require_unit(conn, profile_id, row.unit_id)
    return row


def patch_bookmark(
    conn: Any, profile_id: str, bookmark_id: str, body: schemas.BookmarkPatch
) -> schemas.Bookmark:
    _owned_bookmark(conn, profile_id, bookmark_id)
    with transaction(conn):
        if "label" in body.model_fields_set:
            repo.update_bookmark_label(conn, profile_id, bookmark_id, body.label)
    return _bookmark(_owned_bookmark(conn, profile_id, bookmark_id))


def patch_highlight(
    conn: Any, profile_id: str, highlight_id: str, body: schemas.HighlightPatch
) -> schemas.Highlight:
    _owned_highlight(conn, profile_id, highlight_id)
    with transaction(conn):
        if "note" in body.model_fields_set:
            repo.update_highlight_note(conn, profile_id, highlight_id, body.note)
    return _highlight(_owned_highlight(conn, profile_id, highlight_id))


def delete_bookmark(conn: Any, profile_id: str, bookmark_id: str) -> None:
    _owned_bookmark(conn, profile_id, bookmark_id)
    with transaction(conn):
        repo.delete_bookmark(conn, profile_id, bookmark_id)


def delete_highlight(conn: Any, profile_id: str, highlight_id: str) -> None:
    _owned_highlight(conn, profile_id, highlight_id)
    with transaction(conn):
        repo.delete_highlight(conn, profile_id, highlight_id)


def unit_annotations(conn: Any, profile_id: str, unit_id: str) -> schemas.UnitAnnotations:
    visibility.require_unit(conn, profile_id, unit_id)
    return schemas.UnitAnnotations(
        unit_id=unit_id,
        bookmarks=[_bookmark(r) for r in repo.list_bookmarks(conn, profile_id, unit_id)],
        highlights=[_highlight(r) for r in repo.list_highlights(conn, profile_id, unit_id)],
    )


def work_annotations(conn: Any, profile_id: str, work_id: str) -> schemas.WorkAnnotations:
    visibility.require_work(conn, profile_id, work_id)
    hidden = visibility.for_profile(conn, profile_id).hidden
    groups = [
        schemas.WorkAnnotationGroup(
            unit=schemas.ContinueUnit(id=u.id, track_id=u.track_id, title=u.title, number=u.number),
            bookmarks=[_bookmark(r) for r in repo.list_bookmarks(conn, profile_id, u.id)],
            highlights=[_highlight(r) for r in repo.list_highlights(conn, profile_id, u.id)],
        )
        for u in repo.annotated_units(conn, profile_id, work_id)
        if u.source_id not in hidden
    ]
    return schemas.WorkAnnotations(work_id=work_id, groups=groups)
