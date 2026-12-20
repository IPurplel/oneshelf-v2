"""Phase-5 HTTP contract (docs/plan/phase-5.md 4.3): validation rules every package relies on."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from oneshelf.api import schemas
from oneshelf.settings import defaults

OP = "0f8e2c1a-5b7d-4e3f-9a10-2b3c4d5e6f70"


def test_new_error_codes_exist() -> None:
    codes = set(schemas.ErrorCode.__args__)  # type: ignore[attr-defined]
    assert {"EDIT_CONFLICT", "NAME_TAKEN", "LIMIT_REACHED"} <= codes


@pytest.mark.parametrize("op", ["short", "has space here", "x" * 65, "ünïcode-op-id"])
def test_op_id_shape(op: str) -> None:
    with pytest.raises(ValidationError):
        schemas.CollectionCreate(op_id=op, name="Shounen")


def test_names_are_trimmed_and_nfc() -> None:
    c = schemas.CollectionCreate(op_id=OP, name="  Cafe\u0301 reads  ")
    assert c.name == "Café reads"


@pytest.mark.parametrize("name", ["", "   ", "x" * (defaults.COLLECTION_NAME_MAX_CHARS + 1)])
def test_collection_name_bounds(name: str) -> None:
    with pytest.raises(ValidationError):
        schemas.CollectionCreate(op_id=OP, name=name)


def test_collection_patch_distinguishes_absent_from_null() -> None:
    absent = schemas.CollectionPatch.model_validate({"name": "New"})
    cleared = schemas.CollectionPatch.model_validate({"description": None})
    assert "description" not in absent.model_fields_set
    assert "description" in cleared.model_fields_set and cleared.description is None


def test_order_lists_refuse_duplicates() -> None:
    with pytest.raises(ValidationError):
        schemas.CollectionItemsOrder(work_ids=["a", "b", "a"])


def test_work_tags_dedupe_by_key_and_cap() -> None:
    w = schemas.WorkTagsWrite(names=["Re-read", "re-read", " RE-READ ", "Isekai"])
    assert w.names == ["Re-read", "Isekai"]
    with pytest.raises(ValidationError):
        schemas.WorkTagsWrite(names=[f"t{i}" for i in range(defaults.TAGS_PER_WORK_MAX + 1)])


def test_arabic_tag_names_fold_for_dedupe() -> None:
    w = schemas.WorkTagsWrite(names=["أكشن", "اكشن"])
    assert w.names == ["أكشن"]


def test_note_write_bounds() -> None:
    schemas.NoteWrite(text="", base_revision=3)  # empty = delete the note
    with pytest.raises(ValidationError):
        schemas.NoteWrite(text="x" * (defaults.NOTE_MAX_CHARS + 1), base_revision=0)
    with pytest.raises(ValidationError):
        schemas.NoteWrite(text="x", base_revision=-1)


def test_bookmark_takes_the_progress_locator() -> None:
    b = schemas.BookmarkCreate.model_validate(
        {"op_id": OP, "locator": {"type": "epub", "spine_index": 2, "progression": 0.5, "spine_count": 10}}
    )
    assert b.locator.type == "epub"
    with pytest.raises(ValidationError):
        schemas.BookmarkCreate.model_validate(
            {"op_id": OP, "locator": {"type": "pages", "page_index": 5, "page_count": 5}}
        )


def _epub(**over: Any) -> dict[str, Any]:
    a = {
        "type": "epub_text",
        "spine_index": 1,
        "spine_count": 4,
        "start": 10,
        "end": 25,
        "exact": "a quoted passage",
        "prefix": "before ",
        "suffix": " after",
        "sanitizer_version": 1,
    }
    a.update(over)
    return a


def _region(**over: Any) -> dict[str, Any]:
    a = {"type": "page_region", "page_index": 0, "page_count": 3, "x": 0.1, "y": 0.2, "w": 0.5, "h": 0.3}
    a.update(over)
    return a


ANCHOR = TypeAdapter(schemas.HighlightAnchor)


def test_highlight_anchors_validate() -> None:
    assert ANCHOR.validate_python(_epub()).type == "epub_text"
    assert ANCHOR.validate_python(_region()).type == "page_region"


@pytest.mark.parametrize(
    "bad",
    [
        _epub(end=10),  # empty range
        _epub(spine_index=4),  # outside the spine
        _epub(exact=""),
        _epub(prefix="x" * (defaults.HIGHLIGHT_CONTEXT_MAX_CHARS + 1)),
        _region(w=0),
        _region(x=0.8, w=0.3),  # past the page edge
        _region(page_index=3),
    ],
)
def test_highlight_anchors_refuse(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ANCHOR.validate_python(bad)


def test_correction_write_needs_one_field_and_no_unknown_type() -> None:
    with pytest.raises(ValidationError):
        schemas.WorkCorrectionWrite()
    with pytest.raises(ValidationError):
        schemas.WorkCorrectionWrite(content_type="unknown")  # type: ignore[arg-type]
    c = schemas.WorkCorrectionWrite(title="  The real title ", reading_direction="rtl")
    assert c.title == "The real title"


def test_smart_query_defaults_and_bounds() -> None:
    q = schemas.SmartQuery()
    assert q.v == 1 and q.sort == "recent" and q.states == [] and q.text == ""
    with pytest.raises(ValidationError):
        schemas.SmartQuery(tags_any=[f"t{i}" for i in range(defaults.SMART_QUERY_MAX_IDS + 1)])
    with pytest.raises(ValidationError):
        schemas.SmartQuery.model_validate({"v": 2})
    with pytest.raises(ValidationError):
        schemas.SmartQuery.model_validate({"unknown_rule": True})


def test_history_and_stats_shapes() -> None:
    assert set(schemas.StatsRange.__args__) == set(defaults.STATS_RANGES)  # type: ignore[attr-defined]
    schemas.HistorySettings(enabled=False)


def test_book_manifest_names_the_sanitizer_version_for_text_anchors() -> None:
    """P5-9 computes EpubTextAnchor offsets against the served XHTML; the manifest says which sanitizer made it."""
    m = schemas.BookManifest(unit_id="u", title="t", direction="rtl", spine=[], toc=[])
    assert m.sanitizer_version == defaults.SANITIZER_VERSION
    assert m.model_dump()["sanitizer_version"] == defaults.SANITIZER_VERSION


def test_smart_query_lists_are_unique_and_bounded() -> None:
    for field, value in (("content_types", "manga"), ("states", "unread")):
        with pytest.raises(ValidationError):
            schemas.SmartQuery.model_validate({field: [value] * 40000})
        with pytest.raises(ValidationError):
            schemas.SmartQuery.model_validate({field: [value, value]})
    every_type = list(schemas.ContentType.__args__)  # type: ignore[attr-defined]
    every_state = list(schemas.SmartState.__args__)  # type: ignore[attr-defined]
    q = schemas.SmartQuery.model_validate({"content_types": every_type, "states": every_state})
    assert len(q.content_types) == defaults.SMART_QUERY_MAX_CONTENT_TYPES
    assert len(q.states) == defaults.SMART_QUERY_MAX_STATES
