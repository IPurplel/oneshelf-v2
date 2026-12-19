"""P3-4: the ``local`` source answers from memory only (no database, no network)."""

from __future__ import annotations

import sqlite3

import pytest

from oneshelf.files.local_index import LocalIndex
from oneshelf.library import catalog_local
from oneshelf.sources.base import Priority, SourceError, Ticket, UnitMeta
from oneshelf.sources.local import LocalAdapter, LocalTitles


def make(db: sqlite3.Connection, title: str, *, language: str = "en", units: int = 1) -> str:
    meta = catalog_local.LocalMeta(
        title=title,
        creator=None,
        language=language,
        content_type="book",
        direction="ltr",
        unit_title=title,
        unit_number=None,
        unit_volume=None,
        unit_type="one_shot",
        page_count=None,
        cover_url=None,
    )
    work_id = None
    for _ in range(units):
        work_id, _, _ = catalog_local.create_local_unit(db, meta, work_id)
    assert work_id
    return work_id


@pytest.fixture
def adapter(db: sqlite3.Connection) -> LocalAdapter:
    make(db, "ألف ليلة وليلة", language="ar", units=2)
    make(db, "The Count of Monte Cristo")
    titles = LocalTitles()
    titles.reload(db)
    return LocalAdapter(LocalIndex(), titles)


def test_search_by_arabic_title_ignores_diacritics_and_alef_forms(adapter: LocalAdapter) -> None:
    for q in ("ليلة", "الف ليلة", "أَلف"):
        res = adapter.search(q, 1, languages=["ar"])
        assert [i.title for i in res.items] == ["ألف ليلة وليلة"], q
    assert res.next_page is None


def test_search_by_latin_title_is_case_insensitive(adapter: LocalAdapter) -> None:
    assert [i.title for i in adapter.search("monte CRISTO", 1, languages=["en"]).items] == [
        "The Count of Monte Cristo"
    ]
    assert adapter.search("nothing like it", 1, languages=["en"]).items == ()


def test_search_respects_the_language_filter(adapter: LocalAdapter) -> None:
    assert adapter.search("monte", 1, languages=["ar"]).items == ()


def test_get_work_and_list_units_come_from_memory(adapter: LocalAdapter) -> None:
    item = adapter.search("ليلة", 1, languages=["ar"]).items[0]
    meta = adapter.get_work(item.source_key)
    assert meta.title == "ألف ليلة وليلة" and meta.reading_direction == "ltr"
    cat = adapter.list_units(item.source_key, "ar")
    assert len(cat.units) == 2 and cat.complete and all(isinstance(u, UnitMeta) for u in cat.units)
    assert all(u.availability == "available" for u in cat.units)
    with pytest.raises(SourceError) as e:
        adapter.get_work("local:unknown")
    assert e.value.code == "not_found"


def test_page_and_book_calls_raise_capability(adapter: LocalAdapter) -> None:
    t = Ticket(Priority.INTERACTIVE)
    for call in (lambda: adapter.page_descriptor("k", ticket=t), lambda: adapter.book_file("k")):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"


def test_adapter_is_unrated_and_has_no_host_classes(adapter: LocalAdapter) -> None:
    assert adapter.info.rating_scheme is None and adapter.host_classes == ()
    assert adapter.search("monte", 1, languages=["en"]).items[0].content_rating is None
