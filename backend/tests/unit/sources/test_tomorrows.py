"""365tomorrows: months as works, stories as units, one EPUB per story (docs/source-ledger/tomorrows.md)."""

from __future__ import annotations

import zipfile
from datetime import date
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import Priority, SourceError, Ticket, UnitMeta
from oneshelf.sources.tomorrows import TomorrowsAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "tomorrows"
SITE = "https://365tomorrows.com"
STORY = f"{SITE}/2026/12/23/emissary/"


def _fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type="text/html")


def _http() -> FakeSourceHttp:
    routes = {
        ("GET", f"{SITE}/sitemap_index.xml"): _fx("sitemap_index.xml"),
        ("GET", f"{SITE}/post-sitemap.xml"): FakeResponse(body=b"<urlset/>"),
        ("GET", f"{SITE}/post-sitemap8.xml"): _fx("post-sitemap8.xml"),
        ("GET", f"{SITE}/feed/"): _fx("feed.xml"),
        ("GET", f"{SITE}/2026/11/"): _fx("month_2026_11_p1.html"),
        ("GET", f"{SITE}/2026/11/page/2/"): _fx("month_2026_11_p6.html"),
        ("GET", STORY): _fx("story_emissary.html"),
    }
    return FakeSourceHttp(routes, classes=TomorrowsAdapter().host_classes)


def _adapter(tmp_path: Path, http: FakeSourceHttp) -> TomorrowsAdapter:
    return TomorrowsAdapter(data_dir=tmp_path / "data", work_dir=tmp_path / "build", http=http)


def _built(tmp_path: Path, http: FakeSourceHttp) -> TomorrowsAdapter:
    a = _adapter(tmp_path, http)
    assert a.start_build()
    assert a.wait_built(10)
    return a


def test_crawl_delay_ten_seconds_is_the_declared_budget() -> None:
    (cls,) = TomorrowsAdapter().host_classes
    assert cls.hosts == ("365tomorrows.com",)
    assert (cls.rate_per_s, cls.burst, cls.concurrency) == (0.1, 1, 1)


def test_first_search_builds_the_index_from_the_sitemaps(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    with pytest.raises(SourceError) as e:
        a.search("emissary", 1, languages=["en"])
    assert e.value.code == "catalog_building"
    assert a.wait_built(10)
    (hit,) = a.search("emissary", 1, languages=["en"]).items
    assert (hit.source_key, hit.title) == ("2026-12", "365tomorrows: December 2026")
    assert "Emissary" in hit.alt_titles
    assert all(c.priority is Priority.BACKGROUND for c in http.calls)
    urls = [c.url for c in http.calls]
    assert urls == [f"{SITE}/sitemap_index.xml", f"{SITE}/post-sitemap.xml", f"{SITE}/post-sitemap8.xml"]


def test_search_by_words_month_name_and_key(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    assert [w.source_key for w in a.search("solstice angels", 1, languages=["en"]).items] == ["2026-12"]
    assert [w.source_key for w in a.search("november 2024", 1, languages=["en"]).items] == ["2024-11"]
    assert [w.source_key for w in a.search("2024-11", 1, languages=["en"]).items] == ["2024-11"]
    assert a.search("zzzz", 1, languages=["en"]).items == ()
    assert a.search("  ", 1, languages=["en"]).items == ()


def test_another_profile_language_starts_no_build(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    assert a.search("emissary", 1, languages=["ar"]).items == ()
    assert not a.catalog_building and not http.calls


def test_latest_is_the_months_of_the_feed_from_one_request(tmp_path: Path) -> None:
    http = _http()
    result = _adapter(tmp_path, http).latest(1)
    assert [w.source_key for w in result.items] == ["2026-12"]
    assert "Emissary" in (result.items[0].description or "")
    assert len(http.calls) == 1
    assert _adapter(tmp_path, http).latest(2).items == ()


def test_work_is_a_month_and_needs_no_request(tmp_path: Path) -> None:
    http = _http()
    w = _adapter(tmp_path, http).get_work("2026-11")
    assert (w.title, w.languages, w.content_type) == ("365tomorrows: November 2026", ("en",), "book")
    assert w.source_url == f"{SITE}/2026/11/"
    assert not http.calls


@pytest.mark.parametrize("key", ["2005-07", "2026-13", "../x", "2999-01", "emissary"])
def test_keys_outside_the_archive_are_not_found(tmp_path: Path, key: str) -> None:
    http = _http()
    with pytest.raises(SourceError) as e:
        _adapter(tmp_path, http).get_work(key)
    assert e.value.code == "not_found" and not http.calls
    assert date.today().year >= 2026


def test_units_are_the_stories_oldest_first_with_their_authors(tmp_path: Path) -> None:
    http = _http()
    batches: list[list[str]] = []

    def progress(batch: object) -> bool:
        batches.append([u.source_key for u in batch])  # type: ignore[attr-defined]
        return True

    result = _adapter(tmp_path, http).list_units("2026-11", "en", progress=progress)
    assert result.complete
    keys = [u.source_key for u in result.units]
    assert keys[0] == "2026/11/04/moon-walk" and keys[-1] == "2026/11/30/the-last-variable"
    assert len(keys) == 5 and keys == sorted(keys)
    assert result.units[-1].title == "The Last Variable (Majoki)"
    assert result.units[-1].published_at == "2026-11-30"
    assert [len(b) for b in batches] == [3, 2]  # newest first, as the site lists them
    assert batches[0][0] == "2026/11/30/the-last-variable"
    assert len(http.calls) == 2


def test_an_incremental_update_stops_when_asked(tmp_path: Path) -> None:
    http = _http()
    seen: list[UnitMeta] = []
    result = _adapter(tmp_path, http).list_units("2026-11", "en", progress=lambda b: bool(seen.extend(b)))
    assert not result.complete and result.stopped_early
    assert len(http.calls) == 1


def test_another_language_has_no_units(tmp_path: Path) -> None:
    http = _http()
    assert _adapter(tmp_path, http).list_units("2026-11", "ar").units == ()
    assert not http.calls


def test_book_is_one_story_as_written_with_credit_and_licence(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    ref = a.book_file("2026/12/23/emissary")
    assert (ref.url, ref.format) == (STORY, "epub")
    assert not http.calls
    dest = tmp_path / "s.epub"
    ticket = Ticket(Priority.INTERACTIVE)
    size = a.fetch_book(ref, dest, max_bytes=1 << 20, ticket=ticket)
    assert size == dest.stat().st_size
    assert http.calls[0].ticket is ticket
    with zipfile.ZipFile(dest) as z:
        story, about = z.read("OEBPS/story.xhtml").decode(), z.read("OEBPS/about.xhtml").decode()
    assert "Author: Tom Coupland" in story
    assert "“It’s complicated,” Arbi begins." in story
    assert "class=" not in story and "<script" not in story
    assert "creativecommons.org/licenses/by-nc-nd/3.0/" in about and STORY in about


def test_story_markup_is_kept_and_active_content_dropped(tmp_path: Path) -> None:
    http = _http()
    http.add(
        "GET",
        STORY,
        FakeResponse(
            body=b'<article id="post-1"><h1 class="entry-title">T</h1><div class="entry-content">'
            b'<p>a <em>b</em> <a href="javascript:x()">c</a><br> &lt;d&gt;</p><script>evil()</script>'
            b'<hr><blockquote style="x"><p onclick="y">q</p></blockquote></div></article>'
        ),
    )
    a = _adapter(tmp_path, http)
    dest = tmp_path / "s.epub"
    a.fetch_book(a.book_file("2026/12/23/emissary"), dest, max_bytes=1 << 20, ticket=Ticket(Priority.VIEW))
    with zipfile.ZipFile(dest) as z:
        story = z.read("OEBPS/story.xhtml").decode()
    assert "<p>a <em>b</em> c<br/> &lt;d&gt;</p><hr/><blockquote><p>q</p></blockquote>" in story
    assert "evil" not in story


def test_a_page_without_a_story_leaves_no_file(tmp_path: Path) -> None:
    http = _http()
    http.add("GET", STORY, FakeResponse(body=b"<html><body>gone</body></html>"))
    a = _adapter(tmp_path, http)
    dest = tmp_path / "s.epub"
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            a.book_file("2026/12/23/emissary"), dest, max_bytes=1 << 20, ticket=Ticket(Priority.VIEW)
        )
    assert e.value.code == "parse_error" and not dest.exists()


@pytest.mark.parametrize("key", ["2026/12/23/../x", "2026/12/emissary", "http://evil/"])
def test_bad_unit_keys(tmp_path: Path, key: str) -> None:
    with pytest.raises(SourceError) as e:
        _adapter(tmp_path, _http()).book_file(key)
    assert e.value.code == "not_found"


def test_pasted_links(tmp_path: Path) -> None:
    a = _adapter(tmp_path, _http())
    assert a.resolve_url(STORY) == "2026-12"
    assert a.resolve_url(f"{SITE}/2024/03/") == "2024-03"
    assert a.resolve_url("https://example.org/2024/03/") is None


def test_an_old_index_answers_while_a_new_one_is_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = _http()
    _built(tmp_path, http)
    monkeypatch.setattr(defaults, "TOMORROWS_INDEX_MAX_AGE_S", -1)
    a = _adapter(tmp_path, http)
    assert a.search("emissary", 1, languages=["en"]).items
    assert a.wait_built(10)
    assert len(http.calls) == 6


def test_a_failed_build_is_reported(tmp_path: Path) -> None:
    http = _http()
    http.fail(f"{SITE}/sitemap_index.xml", "connect")
    a = _adapter(tmp_path, http)
    with pytest.raises(SourceError):
        a.search("emissary", 1, languages=["en"])
    a.wait_built(10)
    with pytest.raises(SourceError) as e:
        a.search("emissary", 1, languages=["en"])
    assert e.value.code == "unavailable"
