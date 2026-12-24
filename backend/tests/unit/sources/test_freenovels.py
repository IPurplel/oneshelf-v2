from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.freenovels import FreeNovelsAdapter
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "freenovels"
EPUB = "https://craphound.com/littlebrother/Cory_Doctorow_-_Little_Brother.epub"
KEY = "little-brother"
ROBOTS = {"craphound.com": "robots-craphound.txt", "www.rudyrucker.com": "robots-rudyrucker.txt"}


def make(response: FakeResponse | None = None) -> tuple[FreeNovelsAdapter, FakeSourceHttp]:
    a = FreeNovelsAdapter()
    epub = response or FakeResponse.from_file(FIX / "tiny.epub", media_type="application/epub+zip")
    http = FakeSourceHttp({("GET", EPUB): epub}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def test_info_and_one_class_per_author_host() -> None:
    a = FreeNovelsAdapter()
    assert a.info.id == "freenovels" and a.info.book_format == "epub" and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert {c.name: c.hosts for c in a.host_classes} == {
        "doctorow": ("craphound.com",),
        "rucker": ("www.rudyrucker.com",),
    }
    check_caps("freenovels", a.host_classes)


def test_every_listed_book_is_a_cc_epub_that_robots_allows() -> None:
    rules = {h: Protego.parse((FIX / f).read_text(encoding="utf-8")) for h, f in ROBOTS.items()}
    assert len(defaults.FREENOVELS_BOOKS) == 8
    a = FreeNovelsAdapter()
    for key, book in defaults.FREENOVELS_BOOKS.items():
        ref = a.book_file(key)
        assert ref.format == "epub" and ref.url.startswith("https://") and ref.url.endswith(".epub")
        assert book["licence"].startswith("CC BY-N")
        for url in (ref.url, book["page"]):
            assert rules[urlsplit(url).hostname or ""].can_fetch(url, "OneShelf")


def test_search_needs_no_network_and_shows_the_licence() -> None:
    a, http = make()
    hit = a.search("little brother", 1, languages=["en"]).items[0]
    assert hit.source_key == KEY and hit.content_type == "book" and hit.cover_url is None
    assert hit.creator == "Cory Doctorow"
    assert hit.description is not None and hit.description.startswith("CC BY-NC-SA 3.0 · ")
    assert hit.source_url == "https://craphound.com/littlebrother/download/"
    assert [i.source_key for i in a.search("rucker", 1, languages=["en"]).items] == ["postsingular"]
    assert http.calls == []


def test_search_empty_later_page_and_no_match() -> None:
    a, _ = make()
    assert a.search("  ", 1, languages=["en"]).items == ()
    assert a.search("doctorow", 2, languages=["en"]).items == ()
    assert a.search("zzzz", 1, languages=["en"]).items == ()


@pytest.mark.parametrize(
    "url",
    ["https://craphound.com/littlebrother/download/", EPUB, "http://craphound.com/littlebrother/download"],
)
def test_pasted_links_resolve(url: str) -> None:
    a, _ = make()
    assert a.resolve_url(url) == KEY
    assert [i.source_key for i in a.search(url, 1, languages=["en"]).items] == [KEY]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/littlebrother/download/",
        "https://craphound.com/",
        "https://craphound.com:81/x",
        "a",
    ],
)
def test_other_links_do_not_resolve(url: str) -> None:
    assert FreeNovelsAdapter().resolve_url(url) is None


def test_work_and_single_unit() -> None:
    a, _ = make()
    assert a.get_work(KEY).reading_direction == "ltr"
    seen: list[object] = []
    res = a.list_units(KEY, "en", progress=lambda u: bool(seen.extend(u)) or True)
    assert res.complete and [u.source_key for u in res.units] == [KEY] and len(seen) == 1
    assert res.units[0].unit_type == "one_shot" and res.units[0].availability == "available"
    for call in (a.get_work, a.book_file):
        with pytest.raises(SourceError) as e:
            call("../etc")
        assert e.value.code == "not_found"


def test_fetch_book_downloads_the_epub_unaltered(tmp_path: Path) -> None:
    a, http = make()
    ticket = Ticket(Priority.INTERACTIVE)
    dest = tmp_path / "b.epub"
    size = a.fetch_book(a.book_file(KEY), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=ticket)
    assert size == dest.stat().st_size and dest.read_bytes() == (FIX / "tiny.epub").read_bytes()
    (call,) = http.calls
    assert call.host_classes == ("doctorow",) and call.ticket is ticket


def test_fetch_book_rejects_a_page_that_is_not_an_epub(tmp_path: Path) -> None:
    a, _ = make(FakeResponse(b"<html>moved</html>"))
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError):
        a.fetch_book(a.book_file(KEY), dest, max_bytes=1000, ticket=Ticket(Priority.INTERACTIVE))
    assert not dest.exists()


@pytest.mark.parametrize(
    "ref",
    [
        FileRef("https://craphound.com/x.epub", "epub"),
        FileRef("https://example.org/littlebrother/Cory_Doctorow_-_Little_Brother.epub", "epub"),
        FileRef(EPUB, "pdf"),
    ],
)
def test_fetch_book_only_takes_listed_files(ref: FileRef, tmp_path: Path) -> None:
    a, http = make()
    with pytest.raises(SourceError):
        a.fetch_book(ref, tmp_path / "x", max_bytes=1000, ticket=Ticket(Priority.INTERACTIVE))
    assert http.calls == []


def test_no_pages_covers_or_latest() -> None:
    a, _ = make()
    ticket = Ticket(Priority.INTERACTIVE)
    for call in (
        lambda: a.page_descriptor(KEY, ticket=ticket),
        lambda: a.latest(1),
        lambda: a.fetch_cover(EPUB, ticket=ticket),
    ):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"


def test_status() -> None:
    assert FreeNovelsAdapter().status()[0] == "unavailable"
    a, _ = make()
    assert a.status() == ("ok", None)
