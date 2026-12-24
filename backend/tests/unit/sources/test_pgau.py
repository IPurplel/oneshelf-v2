"""Project Gutenberg Australia: the author lists -> a local index; a book is the site's own EPUB where it has
one, else an EPUB built from its HTML page (docs/source-ledger/pgau.md)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.pgau import PgauAdapter
from oneshelf.sources.pgau.catalog_index import parse_list
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "pgau"
SITE = "https://gutenberg.net.au"
FARM = "ebooks01/0100011h"
FARM_EPUB = f"{SITE}/epub-ebooks/Animal%20Farm%20-%20George%20Orwell.epub"
ELEPHANT = "ebooks02/0200141h"


def _fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type="text/html")


def _epub_bytes() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
    return out.getvalue()


def _http() -> FakeSourceHttp:
    routes = {
        ("GET", f"{SITE}/plusfifty-a-m.html"): _fx("plusfifty-a-m.html"),
        ("GET", f"{SITE}/plusfifty-n-z.html"): _fx("plusfifty-n-z.html"),
        ("GET", f"{SITE}/{FARM}.html"): _fx("animal-farm.html"),
        ("GET", f"{SITE}/{ELEPHANT}.html"): _fx("animal-farm.html"),
        ("GET", FARM_EPUB): FakeResponse(body=_epub_bytes(), media_type="application/epub+zip"),
    }
    return FakeSourceHttp(routes, classes=PgauAdapter().host_classes)


def _adapter(tmp_path: Path, http: FakeSourceHttp) -> PgauAdapter:
    return PgauAdapter(data_dir=tmp_path / "data", work_dir=tmp_path / "build", http=http)


def _built(tmp_path: Path, http: FakeSourceHttp) -> PgauAdapter:
    a = _adapter(tmp_path, http)
    assert a.start_build()
    assert a.wait_built(10)
    return a


def _fetch(a: PgauAdapter, key: str, dest: Path, max_bytes: int = 10**7) -> int:
    return a.fetch_book(a.book_file(key), dest, max_bytes=max_bytes, ticket=Ticket(Priority.VIEW))


def _text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        assert z.namelist()[0] == "mimetype"
        return "".join(z.read(n).decode() for n in z.namelist() if n.startswith("OEBPS/s"))


def test_first_search_builds_the_index_from_the_two_author_lists(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    with pytest.raises(SourceError) as e:
        a.search("animal farm", 1, languages=["en"])
    assert e.value.code == "catalog_building"
    assert a.wait_built(10)
    (hit,) = a.search("animal orwell", 1, languages=["en"]).items
    assert (hit.source_key, hit.title, hit.creator) == (FARM, "Animal Farm", "George ORWELL")
    assert hit.description == "Public domain in Australia. First published 1945."
    assert hit.source_url == f"{SITE}/{FARM}.html"
    assert all(c.priority is Priority.BACKGROUND for c in http.calls)
    assert [c.url for c in http.calls] == [f"{SITE}/plusfifty-a-m.html", f"{SITE}/plusfifty-n-z.html"]


def test_years_and_section_headings_are_not_part_of_an_author(tmp_path: Path) -> None:
    books = list(
        parse_list(
            "<p><b>J E (Jan Ernst) HEERES (1858-1932)</b></p><p><b>NON FICTION</b></p>"
            '<ul><li>A Journal (1898)--<a href="/ebooks06/0600001h.html">HTML</a></li></ul>'
        )
    )
    assert [(b.author, b.title, b.year) for b in books] == [("J E (Jan Ernst) HEERES", "A Journal", "1898")]


def test_only_books_with_an_html_file_are_listed(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    assert a.search("wizard of venus", 1, languages=["en"]).items == ()  # still copyright, no link
    assert a.search("pirates of venus", 1, languages=["en"]).items
    assert a.search("abbott squatters", 1, languages=["en"]).items


def test_authors_still_in_copyright_in_saudi_arabia_are_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("oneshelf.settings.defaults.PGAU_LAST_DEATH_YEAR", 1950)
    a = _built(tmp_path, _http())
    assert a.search("discovery mutch", 1, languages=["en"]).items == ()  # died 1958
    assert a.search("animal orwell", 1, languages=["en"]).items  # died 1950


def test_another_profile_language_starts_no_build(tmp_path: Path) -> None:
    http = _http()
    a = _adapter(tmp_path, http)
    assert a.search("farm", 1, languages=["ar"]).items == ()
    assert not a.catalog_building and not http.calls


def test_volumes_are_units_of_one_work(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    (hit,) = a.search("discoveries stokes", 1, languages=["en"]).items
    units = a.list_units(hit.source_key, "en").units
    assert [u.source_key for u in units] == ["ebooks/e00038", "ebooks/e00039"]
    assert [u.title.rsplit(", ", 1)[1] for u in units] == ["Volume 1", "Volume 2"]
    assert a.book_file("ebooks/e00039") == FileRef(url=f"{SITE}/ebooks/e00039.html", format="epub")


def test_pasted_address_and_unknown_keys(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    assert a.resolve_url(f"http://gutenberg.net.au/{FARM}.html#ch1") == FARM
    assert a.resolve_url("https://www.gutenberg.org/ebooks/84") is None
    work = a.get_work(FARM)
    assert (work.content_type, work.reading_direction) == ("book", "ltr")
    for bad in ("../../etc/passwd", "uploads/x", "ebooks01/9999999h"):
        with pytest.raises(SourceError):
            a.book_file(bad)


def test_the_sites_own_epub_is_downloaded_unchanged(tmp_path: Path) -> None:
    http = _http()
    a = _built(tmp_path, http)
    dest = tmp_path / "farm.epub"
    assert a.book_file(FARM) == FileRef(url=FARM_EPUB, format="epub")
    assert _fetch(a, FARM, dest) == len(_epub_bytes())
    assert dest.read_bytes() == _epub_bytes()


def test_a_dead_epub_link_falls_back_to_the_html_book(tmp_path: Path) -> None:
    http = _http()
    http.add("GET", FARM_EPUB, FakeResponse(status=404))
    a = _built(tmp_path, http)
    dest = tmp_path / "farm.epub"
    _fetch(a, FARM, dest)
    assert "Mr. Jones, of the Manor Farm" in _text(dest)


def test_a_book_without_epub_is_built_from_its_page_keeping_the_licence_header(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    dest = tmp_path / "e.epub"
    size = _fetch(a, ELEPHANT, dest)
    assert size == dest.stat().st_size
    text = _text(dest)
    assert "Mr. Jones, of the Manor Farm" in text and "eBook No.: 0100011h.html" in text
    assert "Project Gutenberg Australia" in text and "life of the author plus 50 years" in text
    assert "<script" not in text and "<img" not in text and 'href="' not in text
    assert "Google Site Search" not in text


def test_too_large_leaves_no_file(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    dest = tmp_path / "x.epub"
    with pytest.raises(SourceError) as e:
        _fetch(a, ELEPHANT, dest, max_bytes=100)
    assert e.value.code == "too_large" and not dest.exists()


def test_an_address_outside_the_book_folders_is_refused(tmp_path: Path) -> None:
    a = _built(tmp_path, _http())
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(url=f"{SITE}/uploads/x.epub", format="epub"),
            tmp_path / "x",
            max_bytes=10,
            ticket=Ticket(Priority.VIEW),
        )
    assert e.value.code == "forbidden_host"


def test_a_whole_word_comes_before_one_inside_another_word(tmp_path: Path) -> None:
    http = _http()
    http.routes[("GET", f"{SITE}/plusfifty-a-m.html")] = FakeResponse(
        body=(
            b"<p><b>A ADAMS (1859-1935)</b></p>"
            b'<ul><li>The Sheep (1903)--<a href="/ebooks01/0100001h.html">HTML</a></li></ul>'
            b"<p><b>H HAGGARD (1856-1925)</b></p>"
            b'<ul><li>She (1887)--<a href="/ebooks01/0100002h.html">HTML</a></li></ul>'
        ),
        media_type="text/html",
    )
    a = _built(tmp_path, http)
    assert [x.title for x in a.search("she", 1, languages=["en"]).items][:2] == ["She", "The Sheep"]
