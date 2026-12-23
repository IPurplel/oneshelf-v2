from __future__ import annotations

import gzip
import threading
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError, Ticket
from oneshelf.sources.gutenberg import GutenbergAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).parent.parent.parent / "fixtures" / "sources" / "gutenberg"
CSV_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741


def csv_gz(name: str = "pg_catalog_sample.csv") -> bytes:
    return gzip.compress((FX / name).read_bytes())


def make(
    tmp_path: Path, routes: dict[tuple[str, str], FakeResponse] | None = None
) -> tuple[GutenbergAdapter, FakeSourceHttp]:
    probe = GutenbergAdapter(http=FakeSourceHttp(), index_dir=tmp_path)
    http = FakeSourceHttp(
        routes or {("GET", CSV_URL): FakeResponse(csv_gz(), media_type="application/gzip")},
        classes=probe.host_classes,
    )
    return GutenbergAdapter(http=http, index_dir=tmp_path), http


def built(tmp_path: Path) -> tuple[GutenbergAdapter, FakeSourceHttp]:
    ad, http = make(tmp_path)
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def test_info() -> None:
    ad = GutenbergAdapter(http=FakeSourceHttp(), index_dir=Path("/nonexistent-never-created"))
    assert ad.info.id == "gutenberg" and ad.info.rating_scheme is None
    assert ad.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    c = ad.host_classes[0]
    spec = defaults.GUTENBERG_CLASSES["gutenberg"]
    assert (c.name, c.rate_per_s, c.concurrency, c.hosts) == (
        "gutenberg",
        spec["rate_per_s"],
        2,
        ("www.gutenberg.org",),
    )


def test_search_before_build_raises_and_starts_build(tmp_path: Path) -> None:
    gate = threading.Event()
    body = csv_gz()

    class Slow(FakeSourceHttp):
        def download(self, url, dest, **kw):  # type: ignore[no-untyped-def]
            gate.wait(5)
            return super().download(url, dest, **kw)

    ad = GutenbergAdapter(
        http=Slow({("GET", CSV_URL): FakeResponse(body, media_type="application/gzip")}), index_dir=tmp_path
    )
    with pytest.raises(SourceError) as e:
        ad.search("franken", 1, languages=[])
    assert e.value.code == "catalog_building" and e.value.retry_after == 30
    assert ad.catalog_building
    with pytest.raises(SourceError):  # second call joins the running build, no second download
        ad.search("franken", 1, languages=[])
    gate.set()
    assert ad.wait_built(10)
    assert not ad.catalog_building
    assert [i.source_key for i in ad.search("franken", 1, languages=[]).items] == ["84"]


def test_build_keeps_only_text_and_is_background_and_single_flight(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    ad.start_build()
    ad.start_build()
    assert ad.wait_built(10)
    assert len(http.calls) == 1 and http.calls[0].priority == Priority.BACKGROUND
    assert ad.index_count() == 20  # 22 rows, 2 are Sound/Image


def test_search_by_title_author_subject(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    keys = lambda q, **kw: [i.source_key for i in ad.search(q, 1, languages=kw.get("languages", [])).items]  # noqa: E731
    assert keys("pride prejudice") == ["1342"]
    assert keys("Austen") == ["1342"]
    assert set(keys("dickens")) == {"98", "46"}
    assert keys("vampires") == ["345"]
    assert keys("franken") == ["84"]  # prefix term
    assert keys("les miserables") == ["17989"]  # diacritics folded
    assert keys("nothingmatchesthis") == []
    assert keys("   ") == []


def test_search_listing_fields(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    b = ad.search("frankenstein", 1, languages=[]).items[0]
    assert b.title == "Frankenstein; Or, The Modern Prometheus" and b.creator == "Mary Wollstonecraft Shelley"
    assert b.content_type == "book" and b.languages == ("en",) and b.original_language == "en"
    assert b.cover_url == "https://www.gutenberg.org/cache/epub/84/pg84.cover.medium.jpg"
    assert b.source_url == "https://www.gutenberg.org/ebooks/84" and b.content_rating is None


def test_search_by_number_and_url(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    assert [i.source_key for i in ad.search("84", 1, languages=[]).items] == ["84"]
    assert [
        i.source_key for i in ad.search("https://www.gutenberg.org/ebooks/1342", 1, languages=[]).items
    ] == ["1342"]
    assert ad.search("123456789", 1, languages=[]).items == ()
    assert ad.resolve_url("https://www.gutenberg.org/ebooks/84") == "84"
    assert ad.resolve_url("https://gutenberg.org/ebooks/84.opds") == "84"
    assert ad.resolve_url("https://www.gutenberg.org/ebooks/search/?query=x") is None
    assert ad.resolve_url("https://example.com/ebooks/84") is None


def _catalogue(rows: list[tuple[str, str]]) -> bytes:
    head = "Text#,Type,Issued,Title,Language,Authors,Subjects,LoCC,Bookshelves"
    return gzip.compress(
        "\n".join([head, *(f"{n},Text,2000-01-01,{t},en,,,," for n, t in rows), ""]).encode()
    )


def _built_from(tmp_path: Path, rows: list[tuple[str, str]]) -> tuple[GutenbergAdapter, FakeSourceHttp]:
    ad, http = make(
        tmp_path, {("GET", CSV_URL): FakeResponse(_catalogue(rows), media_type="application/gzip")}
    )
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def test_a_number_finds_that_book_and_titles_holding_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from oneshelf.sources.gutenberg import catalog_index

    monkeypatch.setattr(catalog_index, "PAGE_SIZE", 2)
    rows = [("1812", "Some Other Book"), ("5", "The War of 1812"), ("6", "In 1812"), ("7", "1812 and After")]
    ad, _ = _built_from(tmp_path, rows)
    first = ad.search("1812", 1, languages=[])
    assert first.items[0].source_key == "1812" and first.next_page == 2
    rest = ad.search("1812", 2, languages=[])
    assert rest.next_page is None
    keys = [i.source_key for i in (*first.items, *rest.items)]
    assert sorted(keys) == ["1812", "5", "6", "7"]  # each once


def test_odd_digits_and_huge_numbers_are_ordinary_searches(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    for q in ("²", "9" * 25, "٨٤٨٤٨٤٨٤٨٤٨٤٨٤٨٤٨٤٨٤٨٤٨٤"):
        assert ad.search(q, 1, languages=[]).items == ()
    for key in ("²", "9" * 25):
        with pytest.raises(SourceError) as e:
            ad.get_work(key)
        assert e.value.code == "not_found"
    assert [i.source_key for i in ad.search("٨٤", 1, languages=[]).items] == ["84"]


def test_an_empty_catalogue_never_replaces_a_good_one(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    http.add("GET", CSV_URL, FakeResponse(_catalogue([]), media_type="application/gzip"))
    assert ad.rebuild()
    ad.wait_built(10)
    assert ad.index_count() == 20


def test_language_filter(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    assert [i.source_key for i in ad.search("quijote", 1, languages=["en"]).items] == []
    assert [i.source_key for i in ad.search("quijote", 1, languages=["es", "en"]).items] == ["2000"]
    assert [i.source_key for i in ad.search("divine comedy", 1, languages=["it"]).items] == ["8800"]
    assert [i.source_key for i in ad.search("quijote", 1, languages=["ES-ar"]).items] == ["2000"]


def test_paging_next_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ad, _ = built(tmp_path)
    monkeypatch.setattr("oneshelf.sources.gutenberg.catalog_index.PAGE_SIZE", 2)
    p1 = ad.search("fiction", 1, languages=[])
    assert len(p1.items) == 2 and p1.next_page == 2
    p2 = ad.search("fiction", 2, languages=[])
    assert p2.items and {i.source_key for i in p1.items}.isdisjoint(i.source_key for i in p2.items)


def test_get_work_and_catalog_no_network(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    n = len(http.calls)
    w = ad.get_work("84")
    assert w.title.startswith("Frankenstein") and w.reading_direction == "auto"
    res = ad.list_units("84", "en")
    assert res.complete and len(res.units) == 1
    u = res.units[0]
    assert (u.source_key, u.unit_type, u.availability) == ("84", "one_shot", "available")
    assert len(http.calls) == n
    with pytest.raises(SourceError) as e:
        ad.get_work("424242")
    assert e.value.code == "not_found"


def test_book_file_prefers_epub3_images(tmp_path: Path) -> None:
    opds = "https://www.gutenberg.org/ebooks/84.opds"
    ad, http = make(
        tmp_path, {("GET", opds): FakeResponse.from_file(FX / "ebook-84.opds.xml", "application/atom+xml")}
    )
    ref = ad.book_file("84")
    assert ref.format == "epub" and ref.url == "https://www.gutenberg.org/ebooks/84.epub3.images"
    assert ref.size_hint == 474161
    assert http.calls[0].priority == Priority.INTERACTIVE


def test_book_file_falls_back_to_any_epub(tmp_path: Path) -> None:
    xml = (
        (FX / "ebook-84.opds.xml")
        .read_text()
        .replace(".epub3.images", ".gone")
        .replace("EPUB3 (E-readers incl. Send-to-Kindle)", "x")
    )
    ad, _ = make(
        tmp_path,
        {
            ("GET", "https://www.gutenberg.org/ebooks/84.opds"): FakeResponse(
                xml.encode(), media_type="application/atom+xml"
            )
        },
    )
    assert ad.book_file("84").url.endswith(".epub.images")


def test_book_file_without_epub_is_not_found(tmp_path: Path) -> None:
    xml = (FX / "ebook-84.opds.xml").read_text().replace("application/epub+zip", "application/x-nope")
    ad, _ = make(
        tmp_path,
        {
            ("GET", "https://www.gutenberg.org/ebooks/84.opds"): FakeResponse(
                xml.encode(), media_type="application/atom+xml"
            )
        },
    )
    with pytest.raises(SourceError) as e:
        ad.book_file("84")
    assert e.value.code == "not_found"


def test_book_file_rejects_malformed_xml(tmp_path: Path) -> None:
    ad, _ = make(
        tmp_path,
        {
            ("GET", "https://www.gutenberg.org/ebooks/84.opds"): FakeResponse(
                b"<feed><oops", media_type="application/atom+xml"
            )
        },
    )
    with pytest.raises(SourceError) as e:
        ad.book_file("84")
    assert e.value.code == "parse_error"


def test_book_file_refuses_bad_book_number(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    with pytest.raises(SourceError):
        ad.book_file("../../etc")
    assert http.calls == []


def test_fetch_book_and_cover(tmp_path: Path) -> None:
    epub = b"PK\x03\x04" + b"0" * 100
    url = "https://www.gutenberg.org/ebooks/84.epub3.images"
    cover = "https://www.gutenberg.org/cache/epub/84/pg84.cover.medium.jpg"
    ad, http = make(
        tmp_path,
        {
            ("GET", url): FakeResponse(epub, media_type="application/epub+zip"),
            ("GET", cover): FakeResponse(b"\xff\xd8\xff", media_type="image/jpeg"),
        },
    )
    from oneshelf.sources.base import FileRef

    dest = tmp_path / "b.epub"
    seen: list[int] = []
    assert ad.fetch_book(
        FileRef(url, "epub"),
        dest,
        max_bytes=10_000,
        ticket=Ticket(Priority.VIEW),
        on_progress=lambda a, b: seen.append(a),
    ) == len(epub)
    assert dest.read_bytes() == epub and seen
    assert ad.fetch_cover(cover, ticket=I).media_type == "image/jpeg"


def test_stale_index_is_served_and_rebuilt(tmp_path: Path) -> None:
    clock = [1_000_000.0]
    probe = GutenbergAdapter(http=FakeSourceHttp(), index_dir=tmp_path)
    http = FakeSourceHttp(
        {("GET", CSV_URL): FakeResponse(csv_gz(), media_type="application/gzip")}, classes=probe.host_classes
    )
    ad = GutenbergAdapter(http=http, index_dir=tmp_path, clock=lambda: clock[0])
    ad.start_build()
    assert ad.wait_built(10)
    assert len(http.calls) == 1
    clock[0] += defaults.GUTENBERG_CATALOG_MAX_AGE_S + 5
    assert ad.search("franken", 1, languages=[]).items  # old index still answers
    assert ad.wait_built(10)
    assert len(http.calls) == 2


def test_failed_build_reports_unavailable_then_retries(tmp_path: Path) -> None:
    ad, http = make(tmp_path, {})
    http.fail(CSV_URL, SourceError("unavailable", "boom"))
    with pytest.raises(SourceError):
        ad.search("x", 1, languages=[])
    ad.wait_built(10)
    with pytest.raises(SourceError) as e:
        ad.search("x", 1, languages=[])
    assert e.value.code == "unavailable" and e.value.retry_after


def test_rebuild_forces_new_download(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    assert ad.rebuild() is True
    assert ad.wait_built(10)
    assert len(http.calls) == 2


def test_status_follows_transport_error(tmp_path: Path) -> None:
    ad, http = make(tmp_path)
    assert ad.status() == ("ok", None)
    http.fail(CSV_URL, "tls")
    ad.start_build()
    ad.wait_built(10)
    assert ad.status() == ("unavailable", "tls")


def test_latest_is_newest_ebook_number_first_and_text_only(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    calls = len(http.calls)
    res = ad.latest(1)
    nums = [int(i.source_key) for i in res.items]
    assert nums == sorted(nums, reverse=True) and nums[0] == 17989
    assert 9999 not in nums and 9998 not in nums  # Sound / Image rows are not in the index
    assert len(http.calls) == calls  # served from the local index, no request


def test_latest_pages_with_next_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from oneshelf.sources.gutenberg import catalog_index

    monkeypatch.setattr(catalog_index, "PAGE_SIZE", 8)
    ad, _ = built(tmp_path)
    p1, p2, p3 = ad.latest(1), ad.latest(2), ad.latest(3)
    assert len(p1.items) == 8 and p1.next_page == 2
    assert len(p2.items) == 8 and p2.next_page == 3
    assert len(p3.items) == 4 and p3.next_page is None
    keys = [i.source_key for r in (p1, p2, p3) for i in r.items]
    assert len(set(keys)) == 20 and [int(k) for k in keys] == sorted(map(int, keys), reverse=True)


def test_latest_stops_at_max_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from oneshelf.sources.gutenberg import catalog_index

    monkeypatch.setattr(catalog_index, "PAGE_SIZE", 1)
    ad, _ = built(tmp_path)
    assert ad.latest(defaults.LATEST_MAX_PAGE).next_page is None
    assert ad.latest(defaults.LATEST_MAX_PAGE - 1).next_page == defaults.LATEST_MAX_PAGE


def test_latest_before_build_raises_catalog_building(tmp_path: Path) -> None:
    gate = threading.Event()
    body = csv_gz()

    class Slow(FakeSourceHttp):
        def download(self, url, dest, **kw):  # type: ignore[no-untyped-def]
            gate.wait(5)
            return super().download(url, dest, **kw)

    probe = GutenbergAdapter(http=FakeSourceHttp(), index_dir=tmp_path)
    http = Slow(
        {("GET", CSV_URL): FakeResponse(body, media_type="application/gzip")}, classes=probe.host_classes
    )
    ad = GutenbergAdapter(http=http, index_dir=tmp_path)
    with pytest.raises(SourceError) as e:
        ad.latest(1)
    assert e.value.code == "catalog_building"
    assert ad.catalog_building
    gate.set()
    assert ad.wait_built(10)
