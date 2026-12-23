from __future__ import annotations

import bz2
import hashlib
import sqlite3
import zipfile
import zlib
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from oneshelf.db.connection import transaction
from oneshelf.library import catalog_read, catalog_write
from oneshelf.reader.books import validate_epub
from oneshelf.settings import defaults
from oneshelf.sources.base import CatalogResult, FileRef, Priority, SourceError, Ticket, UnitMeta, WorkMeta
from oneshelf.sources.governor import check_caps
from oneshelf.sources.wikisource import WikisourceAdapter, export
from oneshelf.sources.wikisource.catalog_index import CatalogIndex
from oneshelf.sources.wikisource.wikitext import to_blocks
from tests import factories
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "wikisource"
BASE = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikisource/"
NAME = "arwikisource-2026-12-01-p10p70.xml.bz2"
SUMS = f"{BASE}2026-12-01/xml/bzip2/SHA256SUMS"
PART = f"{BASE}2026-12-01/xml/bzip2/{NAME}"
EXPORT = bz2.compress((FX / "export_sample.xml").read_bytes())
I = Ticket(Priority.INTERACTIVE)  # noqa: E741
TRUNCATED = "تتمة النص على ويكي مصدر"


@pytest.fixture(autouse=True)
def _tiny_texts(monkeypatch: pytest.MonkeyPatch) -> None:
    # these fixtures are a line or two per page; the minimum itself is tested in test_wikisource_scans
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_TEXT_CHARS", 10)


def routes(*, export: bytes = EXPORT, sha: str | None = None) -> dict[tuple[str, str], FakeResponse]:
    listing = '<a href="../">../</a><a href="2026-11-01/">x</a><a href="2026-12-01/">x</a><a href="2027-01-01/">x</a>'
    digest = sha or hashlib.sha256(export).hexdigest()
    return {
        ("GET", BASE): FakeResponse(listing.encode(), media_type="text/html"),
        # the newest run has no checksum file yet: incomplete, so the one before it is used
        ("GET", f"{BASE}2027-01-01/xml/bzip2/SHA256SUMS"): FakeResponse(status=404),
        ("GET", SUMS): FakeResponse(f"{digest}  {NAME}\n".encode(), media_type="text/plain"),
        ("GET", PART): FakeResponse(export, media_type="application/x-bzip2"),
    }


def make(data_dir: Path, r: dict | None = None, **kw: object) -> tuple[WikisourceAdapter, FakeSourceHttp]:
    http = FakeSourceHttp(routes() if r is None else r, classes=WikisourceAdapter().host_classes)
    return WikisourceAdapter(data_dir=data_dir, http=http, **kw), http  # type: ignore[arg-type]


def built(data_dir: Path) -> tuple[WikisourceAdapter, FakeSourceHttp]:
    ad, http = make(data_dir)
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def keys(ad: WikisourceAdapter, q: str) -> list[str]:
    return [i.source_key for i in ad.search(q, 1, languages=["ar"]).items]


def epub_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        return "".join(z.read(n).decode() for n in z.namelist() if n.startswith("OEBPS/s"))


def test_info_and_host_classes() -> None:
    a = WikisourceAdapter()
    assert a.info.id == "wikisource" and a.info.book_format == "epub" and a.info.languages == ("ar",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    check_caps("wikisource", a.host_classes)
    assert [c.concurrency for c in a.host_classes] == [1]


def test_search_before_build_is_catalog_building(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("النهر", 1, languages=["ar"])
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)


def test_build_takes_newest_complete_run_and_removes_the_download(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    assert [c.url for c in http.calls] == [BASE, f"{BASE}2027-01-01/xml/bzip2/SHA256SUMS", SUMS, PART]
    assert all(c.priority == Priority.BACKGROUND for c in http.calls)
    assert http.calls[-1].ticket is not None and http.calls[-1].ticket.preemptible
    # redirect, disambiguation, author/portal namespaces and the scan-only page are not works
    assert ad.index_count() == 2
    assert not list(tmp_path.rglob("*.bz2*"))


def test_preempted_download_is_retried(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    real, seen = http.download, []

    def flaky(url: str, dest: Path, **kw: object) -> int:
        seen.append(url)
        if len(seen) == 1:
            dest.write_bytes(EXPORT[:10])
            raise SourceError("preempted", "yield")
        return real(url, dest, **kw)  # type: ignore[arg-type]

    http.download = flaky  # type: ignore[method-assign]
    ad.start_build()
    assert ad.wait_built(10)
    assert seen == [PART, PART]


def test_bad_checksum_leaves_no_index_and_no_file(tmp_path: Path) -> None:
    ad, _ = make(tmp_path, routes(sha="0" * 64))
    ad.start_build()
    assert not ad.wait_built(10)
    assert not list(tmp_path.rglob("*.bz2*"))
    with pytest.raises(SourceError) as e:
        ad.search("النهر", 1, languages=["ar"])
    assert e.value.code == "unavailable"


def test_doctype_in_export_is_refused(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    evil = bz2.compress(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><mediawiki/>')
    ad, _ = make(tmp_path, routes(export=evil))
    ad.start_build()
    assert not ad.wait_built(10)
    assert "DTDForbidden" in caplog.text


def test_unchanged_run_is_not_downloaded_again(tmp_path: Path) -> None:
    built(tmp_path)
    later = 10**10
    ad, http = make(tmp_path, clock=lambda: later)
    assert keys(ad, "قصيدة النهر")  # the old index keeps answering
    assert ad.wait_built(10)
    assert PART not in [c.url for c in http.calls]


def test_search_and_work(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    assert keys(ad, "قصيده النهر") == keys(ad, "شاعر") != []
    assert keys(ad, "zzz") == [] and keys(ad, "  ") == []
    assert ad.search("النهر", 1, languages=["en"]).items == ()
    w = ad.get_work(keys(ad, "النهر")[0])
    assert (w.title, w.creator, w.reading_direction) == ("قصيدة النهر", "شاعر تجريبي", "rtl")
    assert w.source_url is not None and w.source_url.startswith("https://ar.wikisource.org/wiki/")
    assert ad.resolve_url(w.source_url) == w.source_key
    assert ad.resolve_url("https://example.org/wiki/x") is None
    with pytest.raises(SourceError):
        ad.get_work("999999")


def test_a_split_work_is_one_unit_keyed_by_the_work(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    key = keys(ad, "الرحلة")[0]
    (unit,) = ad.list_units(key, "ar").units
    assert (unit.source_key, unit.title, unit.number, unit.unit_type) == (
        f"b{key[1:]}",
        "كتاب الرحلة",
        None,
        "one_shot",
    )
    want = ["كتاب الرحلة", "هذا نص الباب الثاني.", "هذا نص الباب الأول."]
    for any_key in (unit.source_key, "p22", "p21"):  # keys stored earlier open the same, whole book
        text = book(ad, tmp_path, any_key)
        assert [text.index(w) for w in want] == sorted(text.index(w) for w in want)
    assert ad.book_file("p21") == ad.book_file("p22") == ad.book_file(unit.source_key)
    for page in ("كتاب_الرحلة", "كتاب_الرحلة/الباب_الأول"):
        assert ad.resolve_url(f"https://ar.wikisource.org/wiki/{page}") == key
    for bad in ("b999999", "bx", "b", f"w{key[1:]}"):
        with pytest.raises(SourceError) as e:
            ad.book_file(bad)
        assert e.value.code == "not_found"


def book(ad: WikisourceAdapter, tmp_path: Path, unit_key: str, max_bytes: int = 10**7) -> str:
    dest = tmp_path / "book.epub"
    ad.fetch_book(ad.book_file(unit_key), dest, max_bytes=max_bytes, ticket=I)
    validate_epub(dest)
    return epub_text(dest)


def built_book(data_dir: Path) -> tuple[WikisourceAdapter, FakeSourceHttp]:
    ad, http = make(data_dir, routes(export=bz2.compress((FX / "export_book.xml").read_bytes())))
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def only_unit(ad: WikisourceAdapter, q: str) -> str:
    (unit,) = ad.list_units(keys(ad, q)[0], "ar").units
    return unit.source_key


PARTS = [
    "توطئة الكتاب العامة.",
    "<h2 id=",
    "نص الفصل الثالث.",
    "نص المبحث الفرعي.",  # nested: follows its parent
    "نص الفصل الأول.",
    "نص الملحق الثاني.",  # unlinked: natural order, after the linked ones
    "نص الملحق العاشر.",
    "المصدر: ويكي مصدر",
]


def assert_order(text: str, parts: list[str]) -> None:
    at = [text.index(p) for p in parts]
    assert at == sorted(at)


def test_book_holds_every_part_in_order(tmp_path: Path) -> None:
    ad, http = built_book(tmp_path)
    key = only_unit(ad, "المقدمة")
    assert key == "b100"
    index = tmp_path / "wikisource_catalog.sqlite"
    before, calls = index.read_bytes(), len(http.calls)
    text = book(ad, tmp_path, key)
    assert_order(text, PARTS)
    for heading in ("الفصل الثالث", "مبحث", "الفصل الأول", "ملحق 2", "ملحق 10"):
        assert f">{heading}</h" in text
    with zipfile.ZipFile(tmp_path / "book.epub") as z:
        assert len([n for n in z.namelist() if n.startswith("OEBPS/s")]) == 6
    assert index.read_bytes() == before and len(http.calls) == calls


def test_book_without_a_top_page_and_with_one_page(tmp_path: Path) -> None:
    ad, _ = built_book(tmp_path)
    key = only_unit(ad, "مجموع")
    assert key == "b200"
    assert_order(book(ad, tmp_path, key), ["<h1>مجموع بلا صدر</h1>", "القطعة التاسعة", "القطعة العاشرة"])
    text = book(ad, tmp_path, only_unit(ad, "رسالة"))
    assert "نص الرسالة القصيرة." in text and "<h2" not in text


def test_a_table_of_contents_root_comes_first(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    assert_order(book(ad, tmp_path, "p22"), ["<p>الباب الثاني</p>", "هذا نص الباب الثاني."])


def test_an_index_from_the_previous_version_still_builds_the_whole_book(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    with closing(sqlite3.connect(tmp_path / "wikisource_catalog.sqlite")) as db:
        db.execute("DROP TABLE IF EXISTS tops")
    assert_order(book(ad, tmp_path, "p22"), ["هذا نص الباب الثاني.", "هذا نص الباب الأول."])


def test_sections_that_do_not_fit_are_left_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ad, _ = built_book(tmp_path)
    ref = ad.book_file("b100")
    dest = tmp_path / "c.epub"
    full = ad.fetch_book(ref, dest, max_bytes=10**7, ticket=I)
    size = ad.fetch_book(ref, dest, max_bytes=full - 100, ticket=I)
    text = epub_text(dest)
    assert size <= full - 100 and "نص الملحق العاشر." not in text
    assert "نص الفصل الأول." in text and "المصدر: ويكي مصدر" in text
    assert TRUNCATED in text and text.index(TRUNCATED) < text.index("المصدر: ويكي مصدر")
    ad.fetch_book(ref, dest, max_bytes=10**7, ticket=I)
    assert TRUNCATED not in epub_text(dest)
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ref, dest, max_bytes=100, ticket=I)
    assert e.value.code == "too_large" and not dest.exists()
    monkeypatch.setattr(defaults, "WIKISOURCE_BOOK_MAX_SECTIONS", 2)
    ad.fetch_book(ref, dest, max_bytes=10**7, ticket=I)
    text = epub_text(dest)
    assert "نص الفصل الثالث." in text and "نص المبحث الفرعي." not in text
    assert TRUNCATED in text


def test_fetch_book_builds_a_sanitized_rtl_epub_without_requests(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    key = keys(ad, "قصيدة")[0]
    (unit,) = ad.list_units(key, "ar").units
    n = len(http.calls)
    dest = tmp_path / "b.epub"
    size = ad.fetch_book(ad.book_file(unit.source_key), dest, max_bytes=10**7, ticket=I)
    assert size == dest.stat().st_size and len(http.calls) == n
    validate_epub(dest)
    text = epub_text(dest)
    for want in (
        'dir="rtl"',
        "المطلع",
        "<p>سطر أول من الشعر</p>",
        "<p>سطر ثان من الشعر</p>",
        "صدر البيت",
        "عجز البيت",
        "رابط",
        "ar.wikisource.org",
    ):
        assert want in text
    for bad in ("<script", "alert(1)", "{{", "[[", "حاشية مخفية", "تعليق", "تصنيف", "متداخل", "'''"):
        assert bad not in text


def test_fetch_book_refuses_foreign_refs_and_respects_the_cap(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    ref = ad.book_file(ad.list_units(keys(ad, "قصيدة")[0], "ar").units[0].source_key)
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(FileRef("https://evil.example/wiki/x", "epub"), dest, max_bytes=10**7, ticket=I)
    assert e.value.code == "forbidden_host"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ref, dest, max_bytes=100, ticket=I)
    assert e.value.code == "too_large" and not dest.exists()


def test_wikitext_never_hangs_on_unbalanced_markup() -> None:
    assert to_blocks("{{" * 50_000 + "[[" * 50_000 + "<ref>" * 20_000 + "نص") is not None
    assert to_blocks("{|\n|-\n| خلية\n|}") == [("p", "خلية")]


def test_defaults() -> None:
    assert defaults.WIKISOURCE_EXPORT_URL == BASE


class Clock:
    def __init__(self, t: float = 4_000_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def attempt(ad: WikisourceAdapter) -> str:
    """One search (which may start a build), waited for; the error code it raised, or "ok"."""
    try:
        ad.search("النهر", 1, languages=["ar"])
    except SourceError as e:
        ad.wait_built(10)
        return e.code
    ad.wait_built(10)
    return "ok"


def urls(http: FakeSourceHttp) -> list[str]:
    return [c.url for c in http.calls]


def test_checksum_mismatch_does_not_download_the_same_run_again(tmp_path: Path) -> None:
    clock = Clock()
    ad, http = make(tmp_path, routes(sha="0" * 64), clock=clock)
    assert attempt(ad) == "catalog_building"
    assert urls(http).count(PART) == 1
    clock.t += 601
    assert attempt(ad) == "unavailable"
    assert urls(http).count(PART) == 1
    clock.t += defaults.WIKISOURCE_STALE_RETRY_S  # the listing is looked at again, the export is not fetched
    attempt(ad)
    assert urls(http).count(SUMS) == 2 and urls(http).count(PART) == 1
    # the record outlives a restart
    ad, http = make(tmp_path, routes(sha="0" * 64), clock=clock)
    attempt(ad)
    assert SUMS in urls(http) and PART not in urls(http)
    # after the catalogue max age the run is tried once more, and success clears the record
    clock.t += defaults.WIKISOURCE_CATALOG_MAX_AGE_S
    ad, http = make(tmp_path, clock=clock)
    attempt(ad)
    assert PART in urls(http) and ad.index_count() == 2
    assert not list(tmp_path.glob("*failed*"))


def test_failure_with_an_old_index_backs_off_for_hours(tmp_path: Path) -> None:
    built(tmp_path)
    clock = Clock()
    bad = routes()
    bad[("GET", BASE)] = FakeResponse(status=500)
    ad, http = make(tmp_path, bad, clock=clock)
    assert attempt(ad) == "ok" and urls(http) == [BASE]
    clock.t += 601
    assert attempt(ad) == "ok" and urls(http) == [BASE]
    clock.t += defaults.WIKISOURCE_STALE_RETRY_S
    assert attempt(ad) == "ok" and urls(http) == [BASE, BASE]


def test_export_larger_than_the_cap_fails_without_an_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_XML_MAX_BYTES", 100)
    ad, _ = make(tmp_path)
    ad.start_build()
    assert not ad.wait_built(10)
    assert "larger than the cap" in caplog.text
    assert not (tmp_path / "wikisource_catalog.sqlite").exists()


def test_doctype_in_utf16_export_is_refused(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    evil = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x [<!ENTITY a "b">]><mediawiki/>'
    ad, _ = make(tmp_path, routes(export=bz2.compress(evil.encode("utf-16"))))
    ad.start_build()
    assert not ad.wait_built(10)
    assert "DTDForbidden" in caplog.text


def test_data_dir_with_uri_characters(tmp_path: Path) -> None:
    ad, _ = built(tmp_path / "a ?#%41 b")
    assert keys(ad, "قصيدة النهر")


def test_runs_accepts_absolute_links() -> None:
    listing = f'<a href="{BASE}2026-12-01/">x</a><a href="/other/x/2026-11-01/">x</a>'
    assert export.runs(listing) == ["2026-12-01", "2026-11-01"]


def test_fill_stops_when_closing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ad, _ = make(tmp_path)
    real = CatalogIndex._stage

    def stage_then_close(self: CatalogIndex, src: object, path: Path) -> None:
        real(self, src, path)  # type: ignore[arg-type]
        self._stop.set()

    monkeypatch.setattr(CatalogIndex, "_stage", stage_then_close)
    ad.start_build()
    assert not ad.wait_built(10)
    assert not (tmp_path / "wikisource_catalog.sqlite").exists()


def test_close_removes_the_temporary_directory() -> None:
    ad = WikisourceAdapter(http=FakeSourceHttp(routes(), classes=WikisourceAdapter().host_classes))
    assert ad.start_build() and ad.wait_built(10)
    directory = ad._idx().path.parent
    ad.close()
    assert not directory.exists()


def test_a_unit_opened_before_the_change_gets_a_new_row(tmp_path: Path, conn: Any) -> None:
    # the book cache, the EPUB derivatives and downloads are keyed by the unit row id
    ad, _ = built_book(tmp_path)
    work = keys(ad, "المقدمة")[0]
    factories.ensure_source(conn, "wikisource")
    meta = WorkMeta(source_key=work, title="كتاب المقدمة", content_type="book")
    old = UnitMeta(source_key="p100", title="كتاب المقدمة", availability="available")
    with transaction(conn):
        w = catalog_write.insert_work(conn, meta)
        tid = catalog_write.insert_track(conn, w.id, "wikisource", meta, "ar").id
        catalog_write.apply_catalog(
            conn, tid, CatalogResult((old,), True), fetched_at="2026-01-01T00:00:00.000Z"
        )
    (before,) = catalog_read.list_units(conn, tid)
    with transaction(conn):
        catalog_write.apply_catalog(
            conn, tid, ad.list_units(work, "ar"), fetched_at="2026-01-02T00:00:00.000Z"
        )
    rows = {u.source_key: u for u in catalog_read.list_units(conn, tid)}
    assert rows["b100"].id != before.id and rows["b100"].missing_since is None
    assert rows["p100"].missing_since is not None


def test_the_unit_key_survives_a_reordered_table_of_contents(tmp_path: Path) -> None:
    xml = (FX / "export_book.xml").read_text(encoding="utf-8")
    first = "* [[/الفصل الثالث]]"
    second = "* [[كتاب المقدمة/الفصل الأول|الأول]]"
    reordered = xml.replace(f"{first}\n{second}", f"{second}\n{first}")
    assert reordered != xml
    found = []
    for name, text in (("a", xml), ("b", reordered)):
        ad, _ = make(tmp_path / name, routes(export=bz2.compress(text.encode())))
        ad.start_build()
        assert ad.wait_built(10)
        found.append(only_unit(ad, "المقدمة"))
    assert found[0] == found[1] == "b100"


def test_book_text_is_bounded_by_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ad, _ = built_book(tmp_path)
    dest = tmp_path / "c.epub"
    ref = ad.book_file("b100")
    monkeypatch.setattr(defaults, "WIKISOURCE_BOOK_MAX_TEXT_BYTES", 250)
    ad.fetch_book(ref, dest, max_bytes=10**7, ticket=I)
    text = epub_text(dest)
    assert "توطئة الكتاب العامة." in text and "نص الملحق العاشر." not in text and TRUNCATED in text
    monkeypatch.setattr(defaults, "WIKISOURCE_BOOK_MAX_TEXT_BYTES", 1)
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ref, dest, max_bytes=10**7, ticket=I)
    assert e.value.code == "too_large"


def test_building_a_book_does_not_open_the_index_once_per_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ad, _ = built_book(tmp_path)
    ref = ad.book_file("b100")
    opened = []
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: opened.append(1) or real(*a, **kw))
    ad.fetch_book(ref, tmp_path / "c.epub", max_bytes=10**7, ticket=I)
    assert len(opened) <= 4  # the book has six parts


@pytest.mark.parametrize("unit_key", ["b100", "p101"])
def test_a_work_that_vanishes_between_two_reads_is_not_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unit_key: str
) -> None:
    ad, _ = built_book(tmp_path)
    monkeypatch.setattr(CatalogIndex, "units", lambda self, work: [])  # the index was swapped
    with pytest.raises(SourceError) as e:
        ad.book_file(unit_key)
    assert e.value.code == "not_found"


def test_a_page_that_parses_to_nothing_gets_no_heading_only_file(tmp_path: Path) -> None:
    ad, _ = built_book(tmp_path)
    with closing(sqlite3.connect(tmp_path / "wikisource_catalog.sqlite")) as db:
        db.execute("UPDATE units SET body = ? WHERE key = 'p103'", (zlib.compress(b""),))
        db.commit()
    text = book(ad, tmp_path, "b100")
    assert "ملحق 10" not in text and "ملحق 2" in text


SEP = "\u2003\u2003"


def test_abyat_rows_become_verses() -> None:
    # one row per line, the two hemistichs split by a double backslash
    text = (
        "{{أبيات|ضبط=لا|\n"
        "صدر أول \\\\ عجز أول\n"
        "\n"
        " \\\\ \n"
        "صدر [[هدف|ثان]] \\\\ {{تشكيل|عجز {{ص|ثان}}}}{{فاصل}}\n"
        "شطر <b>وحيد</b>\n"
        "}}"
    )
    assert to_blocks(text) == [
        ("v", f"صدر أول{SEP}عجز أول"),
        ("v", f"صدر ثان{SEP}عجز ثان"),
        ("v", "شطر وحيد"),
    ]


def test_an_equals_sign_inside_a_poem_does_not_make_it_a_named_parameter() -> None:
    text = "{{أبيات|صدر أول \\\\ عجز أول\nصدر = ثان \\\\ عجز ثان}}"
    assert to_blocks(text) == [("v", f"صدر أول{SEP}عجز أول"), ("v", f"صدر = ثان{SEP}عجز ثان")]


def test_qasida_arguments_are_hemistich_pairs() -> None:
    text = "{{قصيدة1|صدر أول|عجز أول|\nصدر ثان|عجز ثان|\n|عرض=2|خاتمة|}}"
    assert to_blocks(text) == [
        ("v", f"صدر أول{SEP}عجز أول"),
        ("v", f"صدر ثان{SEP}عجز ثان"),
        ("v", "خاتمة"),
    ]


@pytest.mark.parametrize("name", [" أبيات ", "قصيدة 1", "قصيدة_1", "بيت_شعر", "بيت  شعر"])
def test_verse_template_names_tolerate_spaces_and_underscores(name: str) -> None:
    assert to_blocks("{{" + name + "|صدر|عجز}}")[0][0] == "v"


def test_templates_outside_verse_are_still_dropped() -> None:
    assert to_blocks("{{ترويسة|عنوان}}نص{{ص|5}}") == [("p", "نص")]


def test_verse_templates_never_hang() -> None:
    assert to_blocks("{{أبيات|" + "x{{ص|1}}" * 50_000 + "}}")
    assert to_blocks("{{أبيات|" * 50_000 + "نص") is not None


def abyat_export() -> bytes:
    poem = "\n".join(f"صدر البيت رقم {i} \\\\ عجز البيت رقم {i}" for i in range(1, 6))
    xml = (
        "<mediawiki><page><title>قصيدة الأبيات</title><ns>0</ns><id>7</id>"
        f"<revision><text>{{{{أبيات|{poem}}}}}</text></revision></page></mediawiki>"
    )
    return bz2.compress(xml.encode())


def test_a_poem_made_only_of_a_verse_template_is_listed_and_readable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "WIKISOURCE_MIN_TEXT_CHARS", 10_000)  # listed because it is verse
    ad, _ = make(tmp_path, routes(export=abyat_export()))
    ad.start_build()
    assert ad.wait_built(10)
    assert ad.index_count() == 1
    text = book(ad, tmp_path, only_unit(ad, "الأبيات"))
    for i in range(1, 6):
        assert f"<p>صدر البيت رقم {i}{SEP}عجز البيت رقم {i}</p>" in text


def test_a_version_3_index_is_rebuilt_from_a_still_present_export(tmp_path: Path) -> None:
    # pages that held only verse templates were left out of a version 3 index: only the export has them
    built(tmp_path)
    with closing(sqlite3.connect(tmp_path / "wikisource_catalog.sqlite")) as db:
        db.execute("PRAGMA user_version = 3")
        db.commit()
    (tmp_path / "wikisource-export").mkdir()
    (tmp_path / "wikisource-export" / NAME).write_bytes(EXPORT)
    ad, http = make(tmp_path)
    assert keys(ad, "قصيدة النهر")  # the old index keeps answering
    assert ad.wait_built(10)
    assert SUMS in urls(http) and PART not in urls(http)
    with closing(sqlite3.connect(tmp_path / "wikisource_catalog.sqlite")) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4


def test_abyat_subtemplate_reads_as_abyat() -> None:
    """``{{أبيات/ملعب|…}}`` (Imru' al-Qais's mu'allaqa) uses the same rows as ``{{أبيات}}``."""
    blocks = to_blocks("{{أبيات/ملعب|قفا نبك \\\\ من ذكرى حبيب ومنزل\nبسقط اللوى \\\\ بين الدخول فحومل}}")
    text = " ".join(t for _, t in blocks)
    assert "قفا نبك" in text and "فحومل" in text
