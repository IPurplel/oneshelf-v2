from __future__ import annotations

from typing import Any

import pytest

from oneshelf.core.diskcache import CachedFile
from oneshelf.db.connection import transaction
from oneshelf.library import catalog_read, catalog_write
from oneshelf.sources.base import CatalogResult, UnitMeta, WorkMeta
from tests import factories

AT = "2026-01-01T00:00:00.000Z"
LATER = "2026-01-02T00:00:00.000Z"


def u(key: str, **kw: Any) -> UnitMeta:
    return UnitMeta(source_key=key, title=f"T{key}", number=key, availability="available", **kw)


@pytest.fixture
def track(conn: Any) -> Any:
    factories.ensure_source(conn, "fake")
    meta = WorkMeta(
        source_key="w1",
        title="Dungeon",
        alt_titles=("ダンジョン", "مانغا"),
        description="d",
        creator="Blu",
        content_type="manga",
        content_rating="safe",
        cover_url="https://x.test/c.jpg",
        source_url="https://x.test/w1",
        reading_direction="rtl",
    )
    with transaction(conn):
        w = catalog_write.insert_work(conn, meta)
        return catalog_write.insert_track(conn, w.id, "fake", meta, "en")


def order_of(conn: Any, tid: str) -> list[tuple[str, float, str | None]]:
    return [(x.source_key, x.source_order, x.missing_since) for x in catalog_read.list_units(conn, tid)]


def test_insert_work_and_track(conn: Any, track: Any) -> None:
    w = catalog_read.get_work(conn, track.work_id)
    assert w is not None
    assert (w.title, w.original_title, w.content_rating, w.creator, w.description) == (
        "Dungeon",
        "ダンジョン",
        "safe",
        "Blu",
        "d",
    )
    key = conn.execute("SELECT search_key FROM works WHERE id=?", (w.id,)).fetchone()[0]
    assert "dungeon" in key and "مانغا" in key
    assert (track.source_key, track.language, track.reading_direction, track.cover_url) == (
        "w1",
        "en",
        "rtl",
        "https://x.test/c.jpg",
    )
    assert catalog_write.find_track(conn, "fake", "w1", "en") == track
    assert catalog_write.find_track(conn, "fake", "w1", "ar") is None
    assert catalog_write.find_work_for_source_key(conn, "fake", "w1") == w.id
    assert catalog_write.find_work_for_source_key(conn, "fake", "nope") is None


def test_unknown_content_type_is_stored_as_unknown(conn: Any) -> None:
    factories.ensure_source(conn, "fake")
    with transaction(conn):
        w = catalog_write.insert_work(conn, WorkMeta(source_key="x", title="X", content_type="weird"))
    assert w.content_type == "unknown"


def test_update_work_refreshes_rating(conn: Any, track: Any) -> None:
    meta = WorkMeta(source_key="w1", title="Dungeon 2", content_type="manga", content_rating="erotica")
    with transaction(conn):
        catalog_write.update_work_from_meta(conn, track.work_id, meta)
    w = catalog_read.get_work(conn, track.work_id)
    assert w is not None and (w.title, w.content_rating) == ("Dungeon 2", "erotica")


def test_apply_complete_marks_missing_and_present_clears(conn: Any, track: Any) -> None:
    with transaction(conn):
        catalog_write.apply_catalog(
            conn, track.id, CatalogResult((u("a"), u("b"), u("c")), True), fetched_at=AT
        )
    assert order_of(conn, track.id) == [("a", 0, None), ("b", 1, None), ("c", 2, None)]
    with transaction(conn):
        stats = catalog_write.apply_catalog(
            conn, track.id, CatalogResult((u("c"), u("a")), True), fetched_at=LATER
        )
    rows = {k: (o, m) for k, o, m in order_of(conn, track.id)}
    assert rows == {"c": (0, None), "a": (1, None), "b": (2, LATER)}
    assert stats.marked_missing == 1
    t = catalog_read.get_track(conn, track.id)
    assert t is not None and t.catalog_complete and t.catalog_fetched_at == LATER
    with transaction(conn):  # b comes back
        catalog_write.apply_catalog(conn, track.id, CatalogResult((u("a"), u("b")), True), fetched_at=LATER)
    assert {k: m for k, _, m in order_of(conn, track.id)}["b"] is None


def test_incomplete_never_sets_missing_since(conn: Any, track: Any) -> None:  # INV-1
    with transaction(conn):
        catalog_write.apply_catalog(
            conn, track.id, CatalogResult((u("a"), u("b"), u("c")), True), fetched_at=AT
        )
        catalog_write.apply_catalog(conn, track.id, CatalogResult((u("a"),), False), fetched_at=LATER)
    assert all(m is None for _, _, m in order_of(conn, track.id))
    assert len(order_of(conn, track.id)) == 3
    t = catalog_read.get_track(conn, track.id)
    assert t is not None and not t.catalog_complete and t.catalog_fetched_at == LATER


def test_upsert_batch_provisional_order_then_final_renumber(conn: Any, track: Any) -> None:
    # newest-first pages: [5,4,3] then [2,1]
    with transaction(conn):
        n1 = catalog_write.upsert_batch(
            conn, track.id, [u("5"), u("4"), u("3")], first_position=0, newest_first=True, seen_at=AT
        )
    with transaction(conn):
        n2 = catalog_write.upsert_batch(
            conn, track.id, [u("2"), u("1")], first_position=3, newest_first=True, seen_at=AT
        )
    assert (n1, n2) == (3, 2)
    assert [k for k, _, _ in order_of(conn, track.id)] == [
        "1",
        "2",
        "3",
        "4",
        "5",
    ]  # reading order before the total is known
    assert all(o < 0 for _, o, _ in order_of(conn, track.id))
    with transaction(conn):
        again = catalog_write.upsert_batch(
            conn, track.id, [u("5")], first_position=0, newest_first=True, seen_at=AT
        )
    assert again == 0
    with transaction(conn):
        catalog_write.apply_catalog(
            conn, track.id, CatalogResult(tuple(u(k) for k in "12345"), True), fetched_at=LATER
        )
    assert order_of(conn, track.id) == [(k, float(i), None) for i, k in enumerate("12345")]


def test_stopped_early_puts_new_units_at_the_end(conn: Any, track: Any) -> None:
    with transaction(conn):
        catalog_write.apply_catalog(
            conn, track.id, CatalogResult(tuple(u(k) for k in "123"), True), fetched_at=AT
        )
    with transaction(
        conn
    ):  # incremental refresh: newest page brought "5" and "4", then 3 was already known -> stop
        catalog_write.upsert_batch(
            conn, track.id, [u("5"), u("4"), u("3")], first_position=0, newest_first=True, seen_at=LATER
        )
        catalog_write.apply_catalog(
            conn,
            track.id,
            CatalogResult(tuple(u(k) for k in "345"), False, stopped_early=True),
            fetched_at=LATER,
        )
    assert [(k, m) for k, _, m in order_of(conn, track.id)] == [
        ("1", None),
        ("2", None),
        ("3", None),
        ("4", None),
        ("5", None),
    ]
    orders = [o for _, o, _ in order_of(conn, track.id)]
    assert orders == sorted(orders) and all(o >= 0 for o in orders)
    t = catalog_read.get_track(conn, track.id)
    assert t is not None and t.catalog_complete  # unchanged


def test_unit_fields_roundtrip(conn: Any, track: Any) -> None:
    meta = UnitMeta(
        source_key="x",
        title="T",
        number="10.5",
        volume="2",
        unit_type="special",
        published_at="2026-01-01T00:00:00Z",
        availability="external",
        external_url="https://pub.test/c",
        groups=("A", "B"),
        page_count=7,
    )
    with transaction(conn):
        catalog_write.apply_catalog(conn, track.id, CatalogResult((meta,), True), fetched_at=AT)
    r = catalog_read.list_units(conn, track.id)[0]
    assert (r.number, r.volume, r.unit_type, r.availability, r.external_url, r.groups, r.page_count) == (
        "10.5",
        "2",
        "special",
        "external",
        "https://pub.test/c",
        ("A", "B"),
        7,
    )


def test_covers(conn: Any, tmp_path: Any) -> None:
    factories.ensure_source(conn, "fake")
    cid = catalog_write.register_cover(conn, "fake", "https://x.test/c.jpg")
    assert cid == catalog_read.cover_id_for("fake", "https://x.test/c.jpg")
    assert catalog_write.register_cover(conn, "fake", "https://x.test/c.jpg") == cid
    row = catalog_write.get_cover(conn, cid)
    assert row is not None and row.file_name is None and row.url == "https://x.test/c.jpg"
    assert catalog_write.get_cover(conn, "nope") is None
    p = tmp_path / "abc"
    p.write_bytes(b"x")
    catalog_write.touch_cover(conn, cid, fetched=CachedFile(p, "image/jpeg", 1))
    row = catalog_write.get_cover(conn, cid)
    assert row is not None and row.file_name == "abc" and row.media_type == "image/jpeg" and row.fetched_at
