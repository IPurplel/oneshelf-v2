"""A Celebration of Women Writers: public-domain local editions, EPUB built from the book's HTML pages
(docs/source-ledger/womenwriters.md)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.womenwriters import WomenWritersAdapter, epub
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "womenwriters"
SITE = "https://digital.library.upenn.edu/women"
FRANCE = "wharton/france/france"
HOWE = "richards/howe/howe-I"


def _fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type="text/html")


def _http() -> FakeSourceHttp:
    routes = {
        ("GET", f"{SITE}/wr-copy.html"): _fx("wr-copy.html"),
        ("GET", f"{SITE}/wr-type.html"): _fx("wr-type.html"),
        ("GET", f"{SITE}/wr-LCSUB.html"): _fx("wr-LCSUB.html"),
        ("GET", f"{SITE}/{FRANCE}.html"): _fx("france.html"),
        ("GET", f"{SITE}/{HOWE}.html"): _fx("howe-I.html"),
        ("GET", f"{SITE}/richards/howe/howe-II.html"): _fx("howe-II.html"),
    }
    return FakeSourceHttp(routes, classes=WomenWritersAdapter().host_classes)


def _adapter(tmp_path: Path, http: FakeSourceHttp) -> WomenWritersAdapter:
    return WomenWritersAdapter(data_dir=tmp_path / "data", work_dir=tmp_path / "build", http=http)


def _built(tmp_path: Path, http: FakeSourceHttp) -> WomenWritersAdapter:
    a = _adapter(tmp_path, http)
    assert a.start_build()
    assert a.wait_built(10)
    return a


def test_robots_crawl_delay_five_seconds_is_the_declared_budget() -> None:
    (cls,) = WomenWritersAdapter().host_classes
    assert cls.hosts == ("digital.library.upenn.edu",)
    assert (cls.rate_per_s, cls.burst, cls.concurrency) == (0.2, 1, 1)


def test_first_search_builds_the_index_from_three_lists(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    with pytest.raises(SourceError) as e:
        a.search("fighting france", 1, languages=["en"])
    assert e.value.code == "catalog_building"
    assert a.wait_built(10)
    (hit,) = a.search("fighting wharton", 1, languages=["en"]).items
    assert (hit.source_key, hit.title, hit.creator) == (FRANCE, "Fighting France", "Edith Wharton")
    assert hit.source_url == f"{SITE}/{FRANCE}.html"
    assert all(c.priority is Priority.BACKGROUND for c in http.calls)
    assert [c.url for c in http.calls] == [f"{SITE}/{n}.html" for n in ("wr-copy", "wr-type", "wr-LCSUB")]


def test_only_public_domain_grown_up_non_religious_local_books_are_listed(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    # listed: Wharton, Millay, Howe. Left out: children's books (by category, subject heading or our own
    # list), religious tracts, post-1926 books (not renewed or with permission), and the huge anthology.
    assert a.index_count() == 3
    for words in (
        "little men",
        "carrots",
        "beautiful joe",
        "womens speaking",
        "mother jones",
        "whose body",
        "struwwelpeter",
        "congress of women",
        "shadows",
    ):
        assert a.search(words, 1, languages=["en"]).items == (), words


def test_a_lists_page_without_the_childrens_categories_keeps_no_index(tmp_path: Path) -> None:
    http = _http()
    http.add("GET", f"{SITE}/wr-type.html", FakeResponse(body=b"<html><body>moved</body></html>"))
    a = _adapter(tmp_path, http)
    assert a.start_build()
    assert not a.wait_built(10)
    with pytest.raises(SourceError) as e:
        a.search("france", 1, languages=["en"])
    assert e.value.code == "unavailable"


def test_another_profile_language_starts_no_build(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    assert a.search("france", 1, languages=["ar"]).items == ()
    assert not a.catalog_building and not http.calls


def test_work_units_and_pasted_address(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    assert a.resolve_url(f"{SITE}/{FRANCE}.html#I") == FRANCE
    assert a.resolve_url("https://example.com/women/a/b.html") is None
    work = a.get_work(FRANCE)
    assert (work.title, work.content_type, work.reading_direction) == ("Fighting France", "book", "ltr")
    (unit,) = a.list_units(FRANCE, "en").units
    assert unit.source_key == FRANCE
    assert a.book_file(unit.source_key) == FileRef(url=f"{SITE}/{FRANCE}.html", format="epub")
    with pytest.raises(SourceError) as e:
        a.get_work("alcott/men/men")
    assert e.value.code == "not_found"
    with pytest.raises(SourceError):
        a.book_file("../../etc/passwd")


def _text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        assert z.namelist()[0] == "mimetype"
        return "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml"))


def test_the_epub_is_the_books_text_without_scripts_or_pictures(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    dest = tmp_path / "france.epub"
    ticket = Ticket(Priority.VIEW)
    size = a.fetch_book(a.book_file(FRANCE), dest, max_bytes=10**7, ticket=ticket)
    assert size == dest.stat().st_size
    text = _text(dest)
    assert "FIGHTING FRANCE" in text and "Public domain in the United States" in text
    assert "A Celebration of Women Writers" in text
    assert "<script" not in text and "<img" not in text and "style=" not in text and 'href="http' not in text
    assert [c.ticket for c in http.calls] == [ticket]


def test_a_second_volume_in_the_same_folder_is_part_of_the_book(tmp_path: Path) -> None:
    http = _http()
    dest = tmp_path / "howe.epub"
    a = _adapter(tmp_path, http)
    a.fetch_book(a.book_file(HOWE), dest, max_bytes=10**7, ticket=Ticket(Priority.VIEW))
    assert "THE SECOND VOLUME" in _text(dest)
    assert [c.url for c in http.calls] == [f"{SITE}/{HOWE}.html", f"{SITE}/richards/howe/howe-II.html"]


def test_a_dead_link_inside_the_book_is_skipped(tmp_path: Path) -> None:
    http = _http()
    http.add("GET", f"{SITE}/richards/howe/howe-II.html", FakeResponse(status=404))
    a = _adapter(tmp_path, http)
    a.fetch_book(a.book_file(HOWE), tmp_path / "h.epub", max_bytes=10**7, ticket=Ticket(Priority.VIEW))
    assert "THE SECOND VOLUME" not in _text(tmp_path / "h.epub")


def test_too_many_pages_or_bytes_leave_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _adapter(tmp_path, _http())
    dest = tmp_path / "x.epub"
    monkeypatch.setattr(defaults, "WOMENWRITERS_MAX_PAGES", 1)
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file(HOWE), dest, max_bytes=10**7, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large"
    with pytest.raises(SourceError):
        a.fetch_book(a.book_file(FRANCE), dest, max_bytes=100, ticket=Ticket(Priority.VIEW))
    assert not dest.exists()


def test_a_page_without_a_book_is_a_parse_error(tmp_path: Path) -> None:
    http = _http()
    http.add("GET", f"{SITE}/{FRANCE}.html", FakeResponse(body=b"<html><body></body></html>"))
    a = _adapter(tmp_path, http)
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file(FRANCE), tmp_path / "x.epub", max_bytes=10**7, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "parse_error"


def _page(body: str) -> FakeResponse:
    return FakeResponse(body=f"<html><body><section id='main'>{body}</section></body></html>".encode())


def test_a_section_inside_a_section_is_read_once() -> None:
    page = epub.parse_page(
        "<body><section id='metadata'>card</section><section id='main'><p>before</p>"
        "<section class='notes'><p>the note</p></section></section></body>"
    )
    text = "".join(b.html for b in page.blocks)
    assert text.count("the note") == 1 and "before" in text and "card" not in text


def test_a_sentence_outside_any_paragraph_stays_in_one_piece() -> None:
    page = epub.parse_page(
        "<body><section>adieu the <i>lively nonsense</i> of<br>wit <!-- x -->&amp; more<p>next</p>"
        "<br><i>alone</i></section></body>"
    )
    html = [b.html for b in page.blocks]
    assert html[0].replace("  ", " ") == "<p>adieu the <i>lively nonsense</i> of<br/>wit &amp; more</p>"
    assert html[1:] == ["<p>next</p>", "<br/>", "<p><i>alone</i></p>"]


def test_a_long_book_inside_one_wrapper_is_still_split(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(epub, "_SPLIT_AT_HEADING", 20)
    page = epub.parse_page(
        "<body><section><div><div><h2>One</h2><p>first chapter text</p><h2>Two</h2><p>second</p></div></div>"
        "<div>loose words <i>kept</i> together, however long</div></section></body>"
    )
    assert [b.heading for b in page.blocks] == ["One", None, "Two", None, None]
    assert page.blocks[-1].html == "<p>loose words <i>kept</i> together, however long</p>"


def test_pages_named_by_page_number_are_read_in_that_order(tmp_path: Path) -> None:
    http = _http()
    folder = f"{SITE}/richards/howe"
    # the preface mentions page 261 before the contents list pages 1, 29 and 261
    http.add(
        "GET",
        f"{SITE}/{HOWE}.html",
        _page(
            "<p>START</p><a href='261.html'>dial</a><a href='preface.html'>P</a>"
            "<a href='1.html'>I</a><a href='29.html'>II</a>"
        ),
    )
    http.add("GET", f"{folder}/preface.html", _page("<p>PREFACE</p>"))
    for n in (1, 29, 261):
        http.add("GET", f"{folder}/{n}.html", _page(f"<p>PAGE{n}.</p>"))
    dest = tmp_path / "h.epub"
    a = _adapter(tmp_path, http)
    a.fetch_book(a.book_file(HOWE), dest, max_bytes=10**7, ticket=Ticket(Priority.VIEW))
    text = _text(dest)
    order = [text.index(w) for w in ("START", "PREFACE", "PAGE1.", "PAGE29.", "PAGE261.")]
    assert order == sorted(order)


def test_a_page_without_words_inside_the_book_is_skipped(tmp_path: Path) -> None:
    http = _http()
    http.add("GET", f"{SITE}/richards/howe/howe-II.html", _page("<img src='plate.gif'>"))
    a = _adapter(tmp_path, http)
    dest = tmp_path / "h.epub"
    assert a.fetch_book(a.book_file(HOWE), dest, max_bytes=10**7, ticket=Ticket(Priority.VIEW)) > 0


def test_the_longest_listed_book_fits_the_page_cap() -> None:
    assert defaults.WOMENWRITERS_MAX_PAGES >= 60  # "Canadian Poets": the contents and a page for each poet
