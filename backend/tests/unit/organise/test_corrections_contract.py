"""Corrections contract (plan 4.4): repo, the in-memory CorrectionStore and the overlay helpers.

Corrections live in their own per-profile table; catalogue writes never touch it (INV-4). The store memoises a
profile's corrections so serving a work (E23, E29, lists) adds at most one query per profile per process.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from oneshelf.api.schemas import WorkSummary
from oneshelf.db.connection import transaction
from oneshelf.organise import corrections, corrections_repo
from oneshelf.organise.corrections_repo import CorrectionRow
from oneshelf.profiles.models import ProfileRow
from tests import factories


def _summary(work_id: str = "w", title: str = "Source title", content_type: str = "manga") -> WorkSummary:
    return WorkSummary(id=work_id, title=title, content_type=content_type, creator=None, cover_id=None)  # type: ignore[arg-type]


def _corr(**kw: Any) -> CorrectionRow:
    base: dict[str, Any] = {
        "work_id": "w",
        "title": None,
        "content_type": None,
        "reading_direction": None,
        "updated_at": "t",
    }
    base.update(kw)
    return CorrectionRow(**base)


def test_repo_round_trip_is_per_profile(conn: Any, member: ProfileRow) -> None:
    other = factories.make_profile(conn, name="Other")
    w = factories.make_work(conn, title="Wrong title")
    with transaction(conn):
        corrections_repo.upsert(
            conn, member.id, w.id, title="Right title", content_type="manhwa", reading_direction=None
        )
    got = corrections_repo.get(conn, member.id, w.id)
    assert got is not None and (got.title, got.content_type, got.reading_direction) == (
        "Right title",
        "manhwa",
        None,
    )
    assert corrections_repo.get(conn, other.id, w.id) is None
    assert [c.work_id for c in corrections_repo.list_for_profile(conn, member.id)] == [w.id]
    row = conn.execute(
        "SELECT title_key FROM work_corrections WHERE profile_id = ? AND work_id = ?", (member.id, w.id)
    ).fetchone()
    assert row["title_key"] == "right title"
    with transaction(conn):
        assert corrections_repo.delete(conn, member.id, w.id) is True
        assert corrections_repo.delete(conn, member.id, w.id) is False
    assert corrections_repo.get(conn, member.id, w.id) is None


def test_upsert_replaces_every_field(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn)
    with transaction(conn):
        corrections_repo.upsert(conn, member.id, w.id, title="A", content_type=None, reading_direction="rtl")
        corrections_repo.upsert(
            conn, member.id, w.id, title=None, content_type="book", reading_direction=None
        )
    got = corrections_repo.get(conn, member.id, w.id)
    assert got is not None and (got.title, got.content_type, got.reading_direction) == (None, "book", None)


def test_store_loads_a_profile_once_and_invalidates(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn)
    store = corrections.CorrectionStore()
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    try:
        assert store.get(conn, member.id, w.id) is None
        assert store.get(conn, member.id, "other-work") is None
        assert len([s for s in statements if "work_corrections" in s]) == 1  # one load for the profile
        with transaction(conn):
            corrections_repo.upsert(
                conn, member.id, w.id, title="New", content_type=None, reading_direction=None
            )
        assert store.get(conn, member.id, w.id) is None  # memo not told yet
        store.invalidate(member.id)
        got = store.get(conn, member.id, w.id)
        assert got is not None and got.title == "New"
    finally:
        conn.set_trace_callback(None)


def test_invalidate_during_a_load_is_not_lost(
    conn: Any, member: ProfileRow, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = factories.make_work(conn)
    store = corrections.CorrectionStore()
    real = corrections_repo.list_for_profile

    def racing(c: Any, profile_id: str) -> Any:
        rows = real(c, profile_id)  # read the pre-write rows ...
        with transaction(c):  # ... then a PUT commits and invalidates before this load returns
            corrections_repo.upsert(
                c, profile_id, w.id, title="New", content_type=None, reading_direction=None
            )
        store.invalidate(profile_id)
        return rows

    monkeypatch.setattr(corrections_repo, "list_for_profile", racing)
    assert store.get(conn, member.id, w.id) is None  # the racing caller may see the older rows
    monkeypatch.setattr(corrections_repo, "list_for_profile", real)
    got = store.get(conn, member.id, w.id)
    assert got is not None and got.title == "New"  # but the stale snapshot was not memoised


def test_store_memo_hit_needs_no_connection(conn: Any, member: ProfileRow) -> None:
    store = corrections.CorrectionStore()
    store.get(conn, member.id, "w")
    closed = sqlite3.connect(":memory:")
    closed.close()
    assert store.get(closed, member.id, "w") is None  # a memo hit never touches the connection


def test_overlay_summary_replaces_title_and_type_only() -> None:
    s = _summary()
    assert corrections.overlay_summary(s, None) == s
    out = corrections.overlay_summary(s, _corr(title="Fixed", content_type="manhwa"))
    assert (out.title, out.content_type, out.id) == ("Fixed", "manhwa", "w")
    out = corrections.overlay_summary(s, _corr(reading_direction="ltr"))
    assert out == s


def test_overlay_summaries_uses_the_store(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn, title="Old")
    with transaction(conn):
        corrections_repo.upsert(conn, member.id, w.id, title="New", content_type=None, reading_direction=None)
    store = corrections.CorrectionStore()
    out = corrections.overlay_summaries(
        store, conn, member.id, [_summary(w.id, "Old"), _summary("x", "Keep")]
    )
    assert [s.title for s in out] == ["New", "Keep"]


def test_corrected_direction() -> None:
    # explicit correction wins over everything
    assert corrections.corrected_direction("ltr", "manga", _corr(reading_direction="vertical")) == "vertical"
    # a corrected type changes an 'auto' track's direction
    assert corrections.corrected_direction("auto", "manga", _corr(content_type="manhwa")) == "vertical"
    # ... but never a track whose direction the source set explicitly
    assert corrections.corrected_direction("rtl", "manga", _corr(content_type="book")) == "rtl"
    assert corrections.corrected_direction("auto", "manga", None) == "rtl"
    assert corrections.corrected_content_type("manga", _corr(content_type="novel")) == "novel"
    assert corrections.corrected_content_type("manga", None) == "manga"
