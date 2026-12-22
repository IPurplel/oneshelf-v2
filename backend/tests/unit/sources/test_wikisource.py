from __future__ import annotations

import bz2
import hashlib
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from oneshelf.reader.books import validate_epub
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.wikisource import WikisourceAdapter, export
from oneshelf.sources.wikisource.catalog_index import CatalogIndex
from oneshelf.sources.wikisource.wikitext import to_blocks
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "wikisource"
BASE = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikisource/"
NAME = "arwikisource-2026-12-01-p10p70.xml.bz2"
SUMS = f"{BASE}2026-12-01/xml/bzip2/SHA256SUMS"
PART = f"{BASE}2026-12-01/xml/bzip2/{NAME}"
EXPORT = bz2.compress((FX / "export_sample.xml").read_bytes())
I = Ticket(Priority.INTERACTIVE)  # noqa: E741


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
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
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


def test_a_split_work_is_one_unit_with_the_old_first_key(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    key = keys(ad, "الرحلة")[0]
    (unit,) = ad.list_units(key, "ar").units
    # the root is only a table of contents, so the first unit key before this change was the first linked page
    assert (unit.source_key, unit.title, unit.number, unit.unit_type) == (
        "p22",
        "كتاب الرحلة",
        None,
        "one_shot",
    )
    want = ["كتاب الرحلة", "هذا نص الباب الثاني.", "هذا نص الباب الأول."]
    for old_key in ("p22", "p21"):  # keys stored earlier open the same, whole book
        text = book(ad, tmp_path, old_key)
        assert [text.index(w) for w in want] == sorted(text.index(w) for w in want)
    assert ad.book_file("p21") == ad.book_file("p22")
    for page in ("كتاب_الرحلة", "كتاب_الرحلة/الباب_الأول"):
        assert ad.resolve_url(f"https://ar.wikisource.org/wiki/{page}") == key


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
    assert key == "p100"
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
    assert key == "p201"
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
    ref = ad.book_file("p100")
    dest = tmp_path / "c.epub"
    full = ad.fetch_book(ref, dest, max_bytes=10**7, ticket=I)
    size = ad.fetch_book(ref, dest, max_bytes=full - 100, ticket=I)
    text = epub_text(dest)
    assert size <= full - 100 and "نص الملحق العاشر." not in text
    assert "نص الفصل الأول." in text and "المصدر: ويكي مصدر" in text
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ref, dest, max_bytes=100, ticket=I)
    assert e.value.code == "too_large" and not dest.exists()
    monkeypatch.setattr(defaults, "WIKISOURCE_BOOK_MAX_SECTIONS", 2)
    ad.fetch_book(ref, dest, max_bytes=10**7, ticket=I)
    text = epub_text(dest)
    assert "نص الفصل الثالث." in text and "نص المبحث الفرعي." not in text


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
