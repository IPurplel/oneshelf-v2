"""SciDev.Net: a section of one edition as a work, articles as units, one text EPUB per article
(docs/source-ledger/scidev.md)."""

from __future__ import annotations

import threading
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest

from oneshelf.core import clock
from oneshelf.settings import defaults
from oneshelf.sources.base import CatalogResult, Priority, SourceError, Ticket, UnitMeta
from oneshelf.sources.scidev import ScidevAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "scidev"
SITE = "https://www.scidev.net"
FEED = f"{SITE}/mena/content/news/feed/"
ART_AR = f"{SITE}/mena/news/innovative-paint-generates-electricity-from-sunlight/"
ART_EN = f"{SITE}/global/features/training-gaps-threaten-fistula-care-in-rural-liberia/"


def _fx(name: str, media: str = "text/html") -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=media)


def _http() -> FakeSourceHttp:
    routes = {
        ("GET", FEED): _fx("feed_mena_news_p1.xml", "application/rss+xml"),
        ("GET", f"{FEED}?paged=2"): FakeResponse(status=404),
        ("GET", ART_AR): _fx("article_ar.html"),
        ("GET", ART_EN): _fx("article_en.html"),
    }
    return FakeSourceHttp(routes, classes=ScidevAdapter().host_classes)


def _adapter(http: FakeSourceHttp | None = None) -> ScidevAdapter:
    return ScidevAdapter(http=http or _http())


def _epub(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        return "".join(z.read(n).decode() for n in z.namelist())


def test_budget_and_info() -> None:
    a = ScidevAdapter()
    (cls,) = a.host_classes
    assert cls.hosts == ("www.scidev.net",)
    assert (cls.rate_per_s, cls.concurrency) == (0.5, 1)
    assert a.info.languages == ("ar", "en")
    assert a.info.book_format == "epub"


def test_latest_lists_the_collections_arabic_first_without_a_request() -> None:
    http = _http()
    items = _adapter(http).latest(1).items
    assert items[0].source_key == "mena/news"
    assert items[0].languages == ("ar",)
    keys = [w.source_key for w in items]
    assert keys.index("mena/role-models") < keys.index("global/news")
    assert "global/analysis-blog" not in keys
    assert http.calls == []


def test_search_by_section_name_in_the_profiles_languages() -> None:
    a = _adapter()
    assert [w.source_key for w in a.search("أخبار", 1, languages=["ar", "en"]).items] == ["mena/news"]
    assert [w.source_key for w in a.search("news", 1, languages=["en"]).items] == ["global/news"]
    science = a.search("scidev", 1, languages=["ar"]).items
    assert science and all(w.languages == ("ar",) for w in science)
    assert a.search("news", 1, languages=["fr"]).items == ()
    assert a.search("zzzz", 1, languages=["en"]).items == ()


def test_work_and_article_addresses() -> None:
    a = _adapter()
    work = a.get_work("mena/news")
    assert work.reading_direction == "rtl"
    assert work.source_url == f"{SITE}/mena/content/news/"
    assert a.get_work("global/news").reading_direction == "ltr"
    assert a.resolve_url(ART_AR) == "mena/news"
    assert a.resolve_url(f"{SITE}/global/content/features/") == "global/features"
    assert a.resolve_url("https://example.com/mena/news/x/") is None
    for bad in ("mena/supported-content", "global/analysis-blog", "nothing"):
        with pytest.raises(SourceError):
            a.get_work(bad)


def _keys(units: object) -> list[str]:
    return [u.source_key.removeprefix("mena/news/") for u in units]  # type: ignore[attr-defined]


def _feed(*slugs: str) -> FakeResponse:
    items = "".join(
        f"<item><title>{s}</title><link>{SITE}/mena/news/{s}/</link>"
        "<pubDate>Sun, 22 Nov 2026 10:00:00 +0000</pubDate></item>"
        for s in slugs
    )
    body = f'<?xml version="1.0"?><rss version="2.0"><channel>{items}</channel></rss>'
    return FakeResponse(body=body.encode(), media_type="application/rss+xml")


def _page(n: int) -> str:
    return FEED if n == 1 else f"{FEED}?paged={n}"


def _pages(*pages: tuple[str, ...]) -> FakeSourceHttp:
    routes = {("GET", _page(n)): _feed(*slugs) for n, slugs in enumerate(pages, 1)}
    routes[("GET", _page(len(pages) + 1))] = FakeResponse(status=404)
    return FakeSourceHttp(routes, classes=ScidevAdapter().host_classes)


def _saved(path: Path, http: FakeSourceHttp) -> ScidevAdapter:
    return ScidevAdapter(data_dir=path, http=http)


def _list(a: ScidevAdapter, progress: object = None) -> CatalogResult:
    out = a.list_units("mena/news", "ar", progress=progress)  # type: ignore[arg-type]
    assert a.wait_idle(5)
    return out


def _all(batch: object) -> bool:
    return True


def test_a_first_listing_answers_after_one_page_and_goes_on_in_the_background(tmp_path: Path) -> None:
    http = _pages(("c",), ("b",), ("a",))
    a = _saved(tmp_path, http)
    out = _list(a)
    assert _keys(out.units) == ["c"]
    assert not out.complete and out.stopped_early  # a partial list never marks stored articles as gone
    assert [c.url for c in http.calls] == [_page(n) for n in (1, 2, 3, 4)]
    assert [c.priority for c in http.calls] == [Priority.INTERACTIVE] + [Priority.BACKGROUND] * 3
    again = _list(a)
    assert again.complete and not again.stopped_early
    assert _keys(again.units) == ["a", "b", "c"]
    assert again.units[-1].published_at == "2026-11-22"
    assert len(http.calls) == 4


def test_a_caller_that_follows_gets_every_article_in_batches(tmp_path: Path) -> None:
    seen: list[str] = []
    out = _list(_saved(tmp_path, _pages(("c",), ("b",), ("a",))), lambda b: not seen.extend(_keys(b)))
    assert out.complete and _keys(out.units) == ["a", "b", "c"]
    assert seen == ["c", "b", "a"]


def test_the_saved_list_is_served_after_a_restart_without_a_request(tmp_path: Path) -> None:
    _list(_saved(tmp_path, _pages(("b",), ("a",))), _all)
    http = _pages()
    out = _list(_saved(tmp_path, http))
    assert out.complete and _keys(out.units) == ["a", "b"]
    assert http.calls == []
    assert [p.name for p in tmp_path.iterdir()] == ["scidev_mena_news.json"]


def test_a_cut_listing_resumes_from_the_last_page_read(tmp_path: Path) -> None:
    http = _pages(("c",), ("b",), ("a",))
    http.fail(_page(3), SourceError("unavailable", "down"))
    out = _list(_saved(tmp_path, http), _all)
    assert out.stopped_early and _keys(out.units) == ["b", "c"]
    http = _pages(("c",), ("b",), ("a",))
    out = _list(_saved(tmp_path, http), _all)
    assert out.complete and _keys(out.units) == ["a", "b", "c"]
    assert [c.url for c in http.calls] == [_page(3), _page(4)]


def test_a_page_of_known_articles_is_not_the_end(tmp_path: Path) -> None:
    http = _pages(("c",), ("b",))
    http.fail(_page(3), SourceError("unavailable", "down"))
    _list(_saved(tmp_path, http), _all)
    out = _list(_saved(tmp_path, _pages(("e",), ("d",), ("c",), ("b",), ("a",))), _all)
    assert out.complete and _keys(out.units) == ["a", "b", "c"]


def test_newer_articles_are_read_daily_until_a_known_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _list(_saved(tmp_path, _pages(("b",), ("a",))), _all)
    later = clock.now() + timedelta(seconds=defaults.SCIDEV_REFRESH_S + 1)
    monkeypatch.setattr(clock, "now", lambda: later)
    http = _pages(("e",), ("d",), ("c", "b"), ("a",))
    http.fail(_page(2), SourceError("unavailable", "down"))
    a = _saved(tmp_path, http)
    assert _keys(_list(a).units) == ["a", "b"]  # what is saved, at once
    assert _keys(_list(a).units) == ["a", "b"]  # a cut refresh keeps nothing: it would leave a gap
    http = _pages(("e",), ("d",), ("c", "b"), ("a",))
    a.bind_http(http)
    seen: list[str] = []
    out = _list(a, lambda b: not seen.extend(_keys(b)))
    assert out.complete and _keys(out.units) == ["a", "b", "c", "d", "e"]
    assert sorted(seen) == ["a", "b", "c", "d", "e"]
    assert [c.url for c in http.calls] == [_page(n) for n in (1, 2, 3)]
    assert all(c.priority is Priority.BACKGROUND for c in http.calls)


def test_the_safety_cap_ends_the_listing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert defaults.SCIDEV_MAX_FEED_PAGES >= 1000
    monkeypatch.setattr(defaults, "SCIDEV_MAX_FEED_PAGES", 2)
    http = _pages(("c",), ("b",), ("a",))
    a = _saved(tmp_path, http)
    _list(a, _all)
    out = _list(a)
    assert not out.complete and _keys(out.units) == ["b", "c"]
    assert len(http.calls) == 2


def test_one_listing_runs_per_section(tmp_path: Path) -> None:
    gate = threading.Event()

    class Slow(FakeSourceHttp):
        def get_text(self, url: str, **kw: object) -> str:  # type: ignore[override]
            if url != FEED:
                assert gate.wait(5)
            return super().get_text(url, **kw)  # type: ignore[arg-type]

    http = Slow(_pages(("b",), ("a",)).routes, classes=ScidevAdapter().host_classes)
    a = _saved(tmp_path, http)
    a.list_units("mena/news", "ar")
    a.list_units("mena/news", "ar")
    gate.set()
    assert a.wait_idle(5)
    assert [c.url for c in http.calls] == [_page(n) for n in (1, 2, 3)]


def test_a_listing_stops_when_asked_and_another_language_asks_nothing() -> None:
    def stop(batch: object) -> bool:
        return False

    a = _adapter()
    out = _list(a, stop)
    assert out.stopped_early and not out.complete
    http = _http()
    assert _adapter(http).list_units("mena/news", "en").units == ()
    assert http.calls == []


def test_a_missing_first_page_is_an_error_not_an_empty_section() -> None:
    http = _http()
    http.add("GET", FEED, FakeResponse(status=404))
    with pytest.raises(SourceError):
        _adapter(http).list_units("mena/news", "ar")


@pytest.mark.parametrize(
    ("url", "key", "words", "author", "licence", "direction"),
    [
        (ART_AR, "mena/news/innovative-paint-generates-electricity-from-sunlight", "حقبة جديدة",
         "حازم بدر", "licenses/by/2.0/", "rtl"),
        (ART_EN, "global/features/training-gaps-threaten-fistula-care-in-rural-liberia",
         "Beoyoolar", "Tina S. Mehnpaine", "licenses/by/3.0/", "ltr"),
    ],
)  # fmt: skip
def test_an_article_is_a_text_epub_with_credit(
    tmp_path: Path, url: str, key: str, words: str, author: str, licence: str, direction: str
) -> None:
    a = _adapter()
    ref = a.book_file(key)
    assert (ref.url, ref.format) == (url, "epub")
    dest = tmp_path / "a.epub"
    assert a.fetch_book(ref, dest, max_bytes=10_000_000, ticket=Ticket(Priority.VIEW)) > 0
    book = _epub(dest)
    day = "2026-10-29" if direction == "rtl" else "2026-11-18"
    for part in (words, author, licence, url, day, f'dir="{direction}"'):
        assert part in book
    for gone in ("<img", "Photo credit", "Advertisements", "Ad-Position", "<script", "footer"):
        assert gone not in book


def test_an_article_without_the_republish_offer_is_not_read(tmp_path: Path) -> None:
    http = _http()
    page = (FIX / "article_en.html").read_bytes().replace(b"republish-popup", b"nothing")
    http.add("GET", ART_EN, FakeResponse(body=page, media_type="text/html"))
    a = _adapter(http)
    ref = a.book_file("global/features/training-gaps-threaten-fistula-care-in-rural-liberia")
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, tmp_path / "x.epub", max_bytes=10_000_000, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "capability"
    assert not (tmp_path / "x.epub").exists()


def test_an_article_over_the_size_cap_leaves_nothing(tmp_path: Path) -> None:
    a = _adapter()
    ref = a.book_file("mena/news/innovative-paint-generates-electricity-from-sunlight")
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, tmp_path / "x.epub", max_bytes=100, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large"
    assert not (tmp_path / "x.epub").exists()


def test_units_type() -> None:
    (first, _) = _list(_adapter(), _all).units
    assert isinstance(first, UnitMeta) and first.availability == "available"


def test_characters_xml_does_not_allow_are_dropped_before_parsing(tmp_path: Path) -> None:
    # live, 2026-12-24: English News page 351 holds NUL characters from pasted Word markup
    http = _pages(("c",), ("b",), ("a",))
    body = http.routes[("GET", _page(2))].body.replace(b"<title>b</title>", b"<title>b\x00\x0b</title>")
    http.routes[("GET", _page(2))] = FakeResponse(body=body, media_type="application/rss+xml")
    out = _list(_saved(tmp_path, http), _all)
    assert out.complete and _keys(out.units) == ["a", "b", "c"]


def test_an_unreadable_later_page_is_skipped_not_the_end(tmp_path: Path) -> None:
    http = _pages(("c",), ("b",), ("a",))
    http.routes[("GET", _page(2))] = FakeResponse(
        body=b"<rss><channel><item>", media_type="application/rss+xml"
    )
    out = _list(_saved(tmp_path, http), _all)
    assert out.complete and _keys(out.units) == ["a", "c"]
