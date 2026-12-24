"""SciDev.Net: a section of one edition as a work, articles as units, one text EPUB per article
(docs/source-ledger/scidev.md)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from oneshelf.sources.base import Priority, SourceError, Ticket, UnitMeta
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


def test_units_are_the_feed_pages_oldest_first_until_the_404() -> None:
    http = _http()
    seen: list[str] = []
    out = _adapter(http).list_units(
        "mena/news", "ar", progress=lambda b: not seen.extend(u.source_key for u in b)
    )
    assert out.complete
    assert [u.source_key for u in out.units] == [
        "mena/news/cop31-opens-with-calls-to-honour-climate-finance-pledges-2",
        "mena/news/cop31-a-new-pledge-on-electrification-and-a-failure-to-reach-a-final-agreement",
    ]
    assert out.units[-1].published_at == "2026-11-22"
    assert len(seen) == 2
    assert [c.url for c in http.calls] == [FEED, f"{FEED}?paged=2"]
    assert all(c.priority is Priority.INTERACTIVE for c in http.calls)


def test_a_listing_stops_when_asked_and_another_language_asks_nothing() -> None:
    def stop(batch: object) -> bool:
        return False

    out = _adapter().list_units("mena/news", "ar", progress=stop)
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
    (first, _) = _adapter().list_units("mena/news", "ar").units
    assert isinstance(first, UnitMeta) and first.availability == "available"
