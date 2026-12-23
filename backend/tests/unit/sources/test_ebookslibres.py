from __future__ import annotations

from pathlib import Path

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.ebookslibres import EbooksLibresAdapter
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "ebookslibres"
ORIGIN = "https://www.ebooksgratuits.com"
ROOT = f"{ORIGIN}/opds/index.php"
RECENT = f"{ORIGIN}/opds/feed.php"
RECENT_2 = f"{ORIGIN}/opds/feed.php?page=1"
GENRE = f"{ORIGIN}/opds/feed.php?mode=genre&id=9"
EPUB = f"{ORIGIN}/newsendbook.php?id=23&format=epub"
I = Ticket(Priority.INTERACTIVE)  # noqa: E741


def xml(name: str) -> FakeResponse:
    return FakeResponse((FX / name).read_bytes(), media_type="application/atom+xml")


def routes() -> dict[tuple[str, str], FakeResponse]:
    return {
        ("GET", ROOT): xml("root.xml"),
        ("GET", RECENT): xml("recent.xml"),
        ("GET", RECENT_2): xml("recent-2.xml"),
        ("GET", GENRE): xml("genre-contemporain.xml"),
        ("GET", EPUB): FakeResponse((FX / "book.epub").read_bytes(), media_type="application/epub+zip"),
    }


def make(
    data_dir: Path | None, extra: dict[tuple[str, str], FakeResponse] | None = None, **kw: object
) -> tuple[EbooksLibresAdapter, FakeSourceHttp]:
    probe = EbooksLibresAdapter()
    http = FakeSourceHttp({**routes(), **(extra or {})}, classes=probe.host_classes)
    return EbooksLibresAdapter(data_dir=data_dir, http=http, **kw), http  # type: ignore[arg-type]


def built(data_dir: Path | None, **kw: object) -> tuple[EbooksLibresAdapter, FakeSourceHttp]:
    ad, http = make(data_dir, **kw)
    ad.start_build()
    assert ad.wait_built(10)
    return ad, http


def test_info_and_budgets() -> None:
    a = EbooksLibresAdapter()
    assert a.info.id == "ebookslibres" and a.info.book_format == "epub"
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    check_caps("ebookslibres", a.host_classes)
    by_name = {c.name: c for c in a.host_classes}
    assert by_name["site"].rate_per_s <= 0.1  # robots Crawl-delay 10
    assert by_name["download"].rate_per_s * 60 < 5  # site notice: at most 5 books a minute


def test_first_search_raises_catalog_building(tmp_path: Path) -> None:
    ad, _ = make(tmp_path)
    with pytest.raises(SourceError) as e:
        ad.search("candide", 1, languages=["fr"])
    assert e.value.code == "catalog_building"
    assert ad.wait_built(10)
    assert not ad.catalog_building


def test_walk_follows_navigation_and_next_at_background_priority(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    assert [c.url for c in http.calls] == [ROOT, RECENT, GENRE, RECENT_2]
    assert {c.priority for c in http.calls} == {Priority.BACKGROUND}
    assert ad.index_count() == 3  # 23, 3543, 611


def test_contemporary_and_pdf_only_books_are_left_out(tmp_path: Path) -> None:
    ad, _ = built(tmp_path)
    for q in ("prive", "aujourd", "journal", "pdf"):
        assert ad.search(q, 1, languages=["fr"]).items == (), q
    for pid in ("900", "901", "902", "903"):
        for call in (ad.get_work, ad.book_file):
            with pytest.raises(SourceError) as e:
                call(pid)
            assert e.value.code == "not_found"


def test_search_work_unit_and_url(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    n = len(http.calls)
    (item,) = ad.search("CANDIDE voltaire", 1, languages=["fr"]).items
    assert (item.source_key, item.creator, item.languages) == ("23", "Voltaire", ("fr",))
    assert item.source_url == f"{ORIGIN}/details.php?book=23"
    assert ad.search("sigrid", 1, languages=["fr"]).items[0].creator == "Sigrid Undset"
    assert ad.search("candide", 1, languages=["ar", "en"]).items == ()
    work = ad.get_work("23")
    assert work.title == "Candide, ou l’optimisme"
    assert work.description == "Candide est chassé du château. Édition Ebooks libres et gratuits"
    (unit,) = ad.list_units("23", "fr").units
    assert (unit.unit_type, unit.availability) == ("one_shot", "available")
    assert ad.resolve_url(f"{ORIGIN}/details.php?book=23") == "23"
    assert ad.resolve_url("https://evil.example/details.php?book=23") is None
    assert ad.search(f"{ORIGIN}/details.php?book=23", 1, languages=["fr"]).items[0].source_key == "23"
    assert len(http.calls) == n  # everything came from the local index


def test_index_survives_a_restart(tmp_path: Path) -> None:
    built(tmp_path)[0].close()
    ad, http = make(tmp_path)
    assert ad.search("candide", 1, languages=["fr"]).items
    assert http.calls == []


def test_a_failed_page_keeps_what_was_read_and_resumes(tmp_path: Path) -> None:
    now = [1_000_000.0]
    ad, http = make(tmp_path, clock=lambda: now[0])
    http.fail(RECENT_2, "timeout")
    ad.start_build()
    ad.wait_built(10)
    assert ad.search("candide", 1, languages=["fr"]).items  # partial index answers
    first = [c.url for c in http.calls]
    now[0] += defaults.EBOOKSLIBRES_CATALOG_RETRY_S + 1
    http._failures.clear()
    http.calls.clear()
    ad.start_build()
    assert ad.wait_built(10)
    assert [c.url for c in http.calls] == [RECENT_2]  # not from the start again
    assert first[0] == ROOT
    assert ad.index_count() == 3


def test_feed_with_a_dtd_is_refused(tmp_path: Path) -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE f [<!ENTITY a "aaaa">]><feed xmlns="http://www.w3.org/2005/Atom">&a;</feed>'
    ad, _ = make(tmp_path, {("GET", ROOT): FakeResponse(bomb, media_type="application/atom+xml")})
    ad.start_build()
    ad.wait_built(10)
    with pytest.raises(SourceError) as e:
        ad.search("candide", 1, languages=["fr"])
    assert e.value.code == "unavailable"


def test_links_leaving_the_catalogue_are_not_followed(tmp_path: Path) -> None:
    evil = (
        (FX / "root.xml")
        .read_bytes()
        .replace(
            b"</feed>",
            b'<entry><title>x</title><link type="application/atom+xml" href="https://evil.example/opds/feed.php"/></entry>'
            b'<entry><title>y</title><link type="application/atom+xml" href="/admin/feed.php"/></entry>'
            b'<entry><title>z</title><link type="application/atom+xml" href="/opds/../admin/feed.php"/></entry></feed>',
        )
    )
    _, http = built(tmp_path, extra={("GET", ROOT): FakeResponse(evil, media_type="application/atom+xml")})
    assert len(http.calls) == 4


def test_book_file_and_download(tmp_path: Path) -> None:
    ad, http = built(tmp_path)
    ref = ad.book_file("23")
    assert ref == FileRef(url=EPUB, format="epub")
    dest = tmp_path / "b.epub"
    assert ad.fetch_book(ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=I) > 0
    assert http.calls[-1].host_classes == ("site", "download")
    for bad in (f"{ORIGIN}/newsendbook.php?id=900&format=epub", "https://evil.example/x.epub"):
        with pytest.raises(SourceError) as e:
            ad.fetch_book(FileRef(url=bad, format="epub"), dest, max_bytes=10_000, ticket=I)
        assert e.value.code == "forbidden_host"


def test_an_html_answer_is_not_a_book(tmp_path: Path) -> None:
    ad, _ = built(
        tmp_path, extra={("GET", EPUB): FakeResponse(b"<html>limite</html>", media_type="text/html")}
    )
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file("23"), dest, max_bytes=10_000, ticket=I)
    assert e.value.code == "unavailable" and not dest.exists()


def test_daily_download_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "EBOOKSLIBRES_DOWNLOADS_PER_DAY", 1)
    now = [1_000_000.0]
    ad, http = built(
        tmp_path,
        clock=lambda: now[0],
        extra={
            ("GET", f"{ORIGIN}/newsendbook.php?id=611&format=epub"): FakeResponse(
                (FX / "book.epub").read_bytes()
            ),
        },
    )
    dest = tmp_path / "b.epub"
    ad.fetch_book(ad.book_file("23"), dest, max_bytes=10_000, ticket=I)
    n = len(http.calls)
    with pytest.raises(SourceError) as e:
        ad.fetch_book(ad.book_file("611"), dest, max_bytes=10_000, ticket=I)
    assert e.value.code == "rate_limited" and e.value.retry_after == pytest.approx(86400)
    assert len(http.calls) == n
    ad.fetch_book(ad.book_file("23"), dest, max_bytes=10_000, ticket=I)  # the same book again is allowed
    now[0] += 86401
    ad.fetch_book(ad.book_file("611"), dest, max_bytes=10_000, ticket=I)


def test_robots_as_reported_allows_what_we_request() -> None:
    """The robots.txt could not be read from the build machine; these are the lines research quoted."""
    rules = Protego.parse(
        "User-agent: *\nDisallow: /admin/\nDisallow: /includes/\nDisallow: /newsendbook.php/\nCrawl-delay: 10\n"
    )
    for url in (ROOT, RECENT, GENRE, EPUB):
        assert rules.can_fetch(url, "OneShelf"), url
    assert not rules.can_fetch(f"{ORIGIN}/newsendbook.php/x", "OneShelf")
    assert rules.crawl_delay("OneShelf") == 10
