"""Scan transclusion (ProofreadPage), works without text, and the index schema version."""

from __future__ import annotations

import bz2
import sqlite3
import time
import zlib
from contextlib import closing
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError
from oneshelf.sources.wikisource import WikisourceAdapter, transclude
from oneshelf.sources.wikisource.catalog_index import CatalogIndex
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
    assert defaults.WIKISOURCE_MIN_TEXT_CHARS >= 100


def test_a_hidden_short_work_still_opens_by_its_key(tmp_path: Path) -> None:
    ad = scans(tmp_path)  # a work saved on a shelf before the minimum existed
    assert ad.get_work("w507").title == "شذرة"
    assert "سطر قصير." in book(ad, tmp_path, ad.list_units("w507", "ar").units[0].source_key)
    assert ad.resolve_url("https://ar.wikisource.org/wiki/شذرة") == "w507"


def test_a_work_with_no_text_at_all_is_not_found(tmp_path: Path) -> None:
    ad = scans(tmp_path)
    for key in ("w505", "w506"):
        for call in (ad.get_work, lambda k: ad.list_units(k, "ar")):
            with pytest.raises(SourceError) as e:
                call(key)
            assert e.value.code == "not_found"
    for unit_key in ("b505", "p506"):
        with pytest.raises(SourceError) as e:
            ad.book_file(unit_key)
        assert e.value.code == "not_found"
    assert ad.resolve_url("https://ar.wikisource.org/wiki/عمل_بلا_نص") is None


def page(n: int, title: str, text: str, ns: int = 0) -> str:
    return (
        f"  <page><title>{title}</title><ns>{ns}</ns><id>{n}</id><revision><id>{n + 1000}</id>"
        f'<model>wikitext</model><format>text/x-wiki</format><text xml:space="preserve">{escape(text)}'
        "</text></revision></page>\n"
    )


def with_pages(*extra: str) -> str:
    return XML.replace("</mediawiki>", "".join(extra) + "</mediawiki>")


def test_a_short_poem_of_verse_lines_is_listed(tmp_path: Path) -> None:
    xml = with_pages(
        page(700, "نتفة الليل", "<poem>\nيا ليل طل\nيا نوم زل\n</poem>"),
        page(701, "بيت مفرد", "{{ترويسة|المؤلف=شاعر}}\n{{بيت|قف دون رأيك|إن الحياة عقيدة}}"),
        page(702, "نثر قصير جدا", "كلام من النثر أطول من الشعر الذي معه بكثير.\n<poem>\nقف\n</poem>"),
    )
    ad = scans(tmp_path, xml)
    assert keys(ad, "نتفة") == ["w700"] and keys(ad, "مفرد") == ["w701"]
    assert keys(ad, "نثر") == []


def test_onlysection_missing_from_a_leaf_gives_nothing_from_it(tmp_path: Path) -> None:
    xml = with_pages(page(710, "قسم الباء وحده", '<pages index="ديوان.pdf" from=1 to=2 onlysection="ب" />'))
    ad = scans(tmp_path, xml)
    text = book(ad, tmp_path, only_unit(ad, "قسم الباء وحده"))
    assert "قسم الباء" in text and "الأولى" not in text


def test_include_and_range_take_each_leaf_once_in_page_order(tmp_path: Path) -> None:
    xml = with_pages(
        page(720, "مرتب", '<pages index="ديوان.pdf" include="4,1-2,2" from=1 to=1 />'),
    )
    ad = scans(tmp_path, xml)
    text = book(ad, tmp_path, only_unit(ad, "مرتب"))
    assert text.count("الأولى") == 1 and text.count("قسم الألف") == 1
    assert text.index("الأولى") < text.index("قسم الألف") < text.index("الرابعة")


def test_hash_section_markers_are_understood_and_not_shown(tmp_path: Path) -> None:
    filler = "كلام طويل من الكتاب المطبوع يكفي ليبلغ النص الحد الأدنى للقراءة هنا. " * 2
    xml = with_pages(
        page(
            730,
            "صفحة:علامات.pdf/1",
            f"## أول ##\nنص القسم الأول. {filler}\n## ثان ##\nنص القسم الثاني. {filler}",
            104,
        ),
        page(731, "مقطع ثان", '<pages index="علامات.pdf" from=1 to=1 onlysection="ثان" />'),
        page(732, "كل المقاطع", '<pages index="علامات.pdf" from=1 to=1 />'),
    )
    ad = scans(tmp_path, xml)
    text = book(ad, tmp_path, only_unit(ad, "مقطع ثان"))
    assert "القسم الثاني" in text and "القسم الأول" not in text
    text = book(ad, tmp_path, only_unit(ad, "كل المقاطع"))
    assert "القسم الأول" in text and "القسم الثاني" in text and "##" not in text and "أول ##" not in text


def test_expanded_text_is_bounded_over_the_whole_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_EXPANDED_TOTAL_MAX_BYTES", 600)
    tag = '<pages index="ديوان.pdf" from=4 to=4 />'
    xml = with_pages(*(page(740 + i, f"نسخة {i}", tag) for i in range(5)))
    ad = scans(tmp_path, xml)
    listed = [q for q in range(5) if keys(ad, f"نسخة {q}")]
    assert len(listed) < 5  # past the budget a tag is left unexpanded, so the page holds no text


def test_a_rebuild_that_failed_after_the_download_reuses_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = routes(export=bz2.compress(XML.encode()))

    def broken(self: CatalogIndex, src: sqlite3.Connection) -> None:
        raise RuntimeError("disk full")

    ad, http = make(tmp_path, r)
    with monkeypatch.context() as m:
        m.setattr(CatalogIndex, "_resolve", broken)
        ad.start_build()
        ad.wait_built(10)
    assert urls(http).count(PART) == 1
    ad, http = make(tmp_path, r)
    ad.start_build()
    assert ad.wait_built(10)
    assert urls(http).count(PART) == 0 and keys(ad, "مباشر")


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


# ---- latest: the newest listed works of the local index -----------------------------------------------------
def latest_keys(ad: WikisourceAdapter, page: int = 1) -> list[str]:
    return [i.source_key for i in ad.latest(page).items]


def test_latest_lists_the_newest_listed_works_first(tmp_path: Path) -> None:
    ad = scans(tmp_path)
    found = latest_keys(ad)
    assert len(found) == ad.index_count()  # every listed work, and only those
    assert found == sorted(found, key=lambda k: -int(k[1:]))  # a higher page id is a newer page
    for hidden in ("w505", "w506", "w507"):  # empty works are not in the index; a short one is not listed
        assert hidden not in found
    assert all(keys(ad, ad.get_work(k).title) for k in found)  # search shows each of them too


def test_latest_items_carry_the_fields_search_gives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_TEXT_CHARS", 10)  # the sample's texts are a line or two
    ad, _ = built(tmp_path)
    for item in ad.latest(1).items:
        (same,) = [
            i for i in ad.search(item.title, 1, languages=["ar"]).items if i.source_key == item.source_key
        ]
        assert item == same


def test_latest_is_answered_from_the_index_without_a_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_TEXT_CHARS", 10)  # the sample's texts are a line or two
    ad, http = built(tmp_path)
    n = len(http.calls)
    assert latest_keys(ad) == ["w20", "w10"]
    assert len(http.calls) == n


def test_latest_pages_with_the_latest_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 2)
    ad = scans(tmp_path)
    everything = []
    page: int | None = 1
    while page is not None:
        res = ad.latest(page)
        assert len(res.items) <= 2
        everything += [i.source_key for i in res.items]
        page = res.next_page
    assert len(everything) == ad.index_count() > 2
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 1)
    monkeypatch.setattr(defaults, "LATEST_MAX_PAGE", 2)
    assert ad.latest(1).next_page == 2 and ad.latest(2).next_page is None
    for page in (0, 3):
        res = ad.latest(page)
        assert res.items == () and res.next_page is None


def test_latest_before_build_is_catalog_building(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.latest(1)
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)
