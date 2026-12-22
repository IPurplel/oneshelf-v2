"""Scan transclusion (ProofreadPage), works without text, and the index schema version."""

from __future__ import annotations

import bz2
import sqlite3
import time
import zlib
from contextlib import closing
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError
from oneshelf.sources.wikisource import WikisourceAdapter, transclude
from tests.unit.sources.test_wikisource import (
    FX,
    PART,
    book,
    built,
    keys,
    make,
    only_unit,
    routes,
    urls,
)

XML = (FX / "export_scans.xml").read_text(encoding="utf-8")


def scans(data_dir: Path, xml: str = XML) -> WikisourceAdapter:
    ad, _ = make(data_dir, routes(export=bz2.compress(xml.encode())))
    ad.start_build()
    assert ad.wait_built(10)
    return ad


def test_pages_tags_become_the_text_of_the_scanned_pages(tmp_path: Path) -> None:
    ad = scans(tmp_path)
    text = book(ad, tmp_path, only_unit(ad, "تجريبي"))
    want = [
        "نص الورقة الأولى.",  # first part: pages 1-2, to the end of section أ
        "قسم الألف",
        "قسم الباء",  # second part: from section ب of page 2 to page 3
        "نص الورقة الثالثة صدر",
        "عجز ملحق",
    ]
    assert [text.index(w) for w in want] == sorted(text.index(w) for w in want)
    assert text.count("قسم الألف") == 1 and text.count("قسم الباء") == 1
    for bad in ("رأس الصفحة", "تذييل الصفحة", "pagequality", "<pages", "&lt;pages", "الرابعة"):
        assert bad not in text


def test_direct_transclusion_include_exclude_and_onlysection(tmp_path: Path) -> None:
    ad = scans(tmp_path)
    assert "نص الورقة الرابعة." in book(ad, tmp_path, only_unit(ad, "مباشر"))
    text = book(ad, tmp_path, only_unit(ad, "مختارات"))
    assert "الأولى" in text and "الرابعة" in text and "الثالثة" not in text and "قسم" not in text
    text = book(ad, tmp_path, only_unit(ad, "وحيد"))
    assert "قسم الباء" in text and "قسم الألف" not in text


def test_the_page_namespace_is_read_from_siteinfo(tmp_path: Path) -> None:
    xml = XML.replace('key="104"', 'key="250"').replace("<ns>104</ns>", "<ns>250</ns>")
    ad = scans(tmp_path / "a", xml)
    assert "الرابعة" in book(ad, tmp_path, only_unit(ad, "مباشر"))
    start, end = XML.index("  <siteinfo>"), XML.index("</siteinfo>\n") + len("</siteinfo>\n")
    ad = scans(tmp_path / "b", XML[:start] + XML[end:])  # no siteinfo: 104
    assert "الرابعة" in book(ad, tmp_path, only_unit(ad, "مباشر"))


def test_one_tag_and_one_page_take_a_bounded_number_of_scans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_TAG_MAX_PAGES", 2)
    ad = scans(tmp_path / "a", XML.replace("from=2 to=3 fromsection=ب", "from=1 to=999999"))
    text = book(ad, tmp_path, only_unit(ad, "تجريبي"))
    assert "قسم الباء" in text and "الثالثة" not in text
    monkeypatch.setattr(defaults, "WIKISOURCE_TRANSCLUDE_MAX_PAGES", 1)
    ad = scans(tmp_path / "b")
    assert "الرابعة" not in book(ad, tmp_path, only_unit(ad, "مختارات"))


def test_works_without_enough_text_are_not_listed(tmp_path: Path) -> None:
    ad = scans(tmp_path)
    assert ad.index_count() == 4
    for q in ("بلا نص", "روابط", "شذرة"):
        assert keys(ad, q) == []
    for key in ("w505", "w506", "w507"):
        for call in (ad.get_work, lambda k: ad.list_units(k, "ar")):
            with pytest.raises(SourceError) as e:
                call(key)
            assert e.value.code == "not_found"
    for unit_key in ("b505", "p507"):
        with pytest.raises(SourceError) as e:
            ad.book_file(unit_key)
        assert e.value.code == "not_found"
    assert ad.resolve_url("https://ar.wikisource.org/wiki/شذرة") is None
    assert defaults.WIKISOURCE_MIN_TEXT_CHARS >= 100


def test_an_index_of_an_older_schema_is_rebuilt_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_TEXT_CHARS", 10)  # the sample's texts are a line or two
    built(tmp_path)
    with closing(sqlite3.connect(tmp_path / "wikisource_catalog.sqlite")) as db:
        db.execute("PRAGMA user_version = 0")
    ad, http = make(tmp_path)
    assert keys(ad, "قصيدة النهر")  # the old index keeps answering
    assert ad.wait_built(10)
    assert urls(http).count(PART) == 1  # the same run, indexed again
    ad, http = make(tmp_path)
    assert keys(ad, "قصيدة النهر")
    assert ad.wait_built(10)
    assert urls(http) == []


def test_hostile_markup_does_not_make_transclusion_slow(tmp_path: Path) -> None:
    n = 100_000
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE scans (title TEXT PRIMARY KEY, body BLOB NOT NULL)")
        db.execute(
            "INSERT INTO scans VALUES ('X/1', ?)", (zlib.compress(("<section begin=" + " " * n).encode()),)
        )
        for text in (
            "{{" + " " * n,
            "<pages " + "a" * n + ">",
            '<pages index=X from=1 to=1 fromsection="a" />',
            '<pages index=X include="' + "7," * n + '7" />',
        ):
            start = time.monotonic()
            transclude.expand(db, text)
            assert time.monotonic() - start < 2
