from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from protego import Protego

from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.nasa import CATALOG_URL, NasaAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "nasa"
ORIGIN = "https://www.nasa.gov"
X15 = "history/x-15-extending-the-frontiers-of-flight"
CAVE = "aeronautics/cave-of-the-winds"
MOON = "history/governing-the-moon"
BOOM = "aeronautics/nasas-sonic-boom-research-takes-shape"
QUIET = "aeronautics/quieting-the-boom-the-shaped-sonic-boom-demonstrator-and-the-quest-for-quiet-supersonic-flight"
UP = f"{ORIGIN}/wp-content/uploads"
X15_EPUB = f"{UP}/2015/01/601240main_X15ExtendingFrontiersFlight-ebook.epub?emrc=4151e3"
CAVE_PDF = f"{UP}/2015/03/Cave_of_the_Winds_pdf.pdf?emrc=47b1c5"
PAGES = {
    X15: "x15.html",
    CAVE: "cave.html",
    MOON: "governing.html",
    BOOM: "sonic-boom.html",
    QUIET: "quieting.html",
}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def epub_bytes(tmp_path: Path) -> bytes:
    p = tmp_path / "src.epub"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", "<container/>")
    return p.read_bytes()


def make(clock: Clock | None = None) -> tuple[NasaAdapter, FakeSourceHttp]:
    a = NasaAdapter(clock=clock or Clock())
    routes = {("GET", CATALOG_URL): FakeResponse.from_file(FIX / "ebooks.html", media_type="text/html")}
    for key, name in PAGES.items():
        routes[("GET", f"{ORIGIN}/{key}/")] = FakeResponse.from_file(FIX / name, media_type="text/html")
    http = FakeSourceHttp(routes, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def test_info_and_host_classes() -> None:
    a = NasaAdapter()
    assert a.info.id == "nasa" and a.info.languages == ("en",) and a.info.book_format is None
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert a.status()[0] == "unavailable"
    check_caps("nasa", a.host_classes)


def test_robots_allows_our_paths() -> None:
    rules = Protego.parse((FIX / "robots.txt").read_text(encoding="utf-8"))
    assert rules.can_fetch(CATALOG_URL, "OneShelf") and rules.can_fetch(X15_EPUB, "OneShelf")
    assert rules.crawl_delay("OneShelf") is None


def test_search_lists_only_books_on_www_nasa_gov_from_one_request() -> None:
    a, http = make()
    res = a.search("o", 1, languages=["en"])
    assert {i.source_key for i in res.items} == {X15, CAVE, BOOM, MOON}  # science.nasa.gov is left out
    (hit,) = a.search("x-15 frontiers", 1, languages=["en"]).items
    assert hit.title == "X-15: Extending the Frontiers of Flight"
    assert hit.content_type == "book" and hit.languages == ("en",)
    assert hit.source_url == f"{ORIGIN}/{X15}/"
    assert hit.cover_url is not None and hit.cover_url.startswith(f"{UP}/") and "?" not in hit.cover_url
    assert [c.url for c in http.calls] == [CATALOG_URL]
    assert http.calls[0].priority == Priority.INTERACTIVE and http.calls[0].host_classes == ("site",)


def test_no_request_for_a_blank_query_or_a_profile_without_english() -> None:
    a, http = make()
    assert a.search(" ", 1, languages=["en"]).items == ()
    assert a.search("moon", 0, languages=["en"]).items == ()
    assert a.search("moon", 1, languages=["ar"]).items == ()
    assert http.calls == []


def test_list_is_kept_then_refreshed_and_the_old_copy_survives_a_failure() -> None:
    clock = Clock()
    a, http = make(clock)
    a.search("moon", 1, languages=["en"])
    a.search("moon", 1, languages=["en"])
    assert len(http.calls) == 1
    clock.now += 25 * 3600
    http.fail(CATALOG_URL, SourceError("unavailable", "boom"))
    assert len(a.search("moon", 1, languages=["en"]).items) == 1
    assert len(http.calls) == 2


def test_a_list_page_without_books_is_a_parse_error() -> None:
    a, http = make()
    http.add("GET", CATALOG_URL, FakeResponse(b"<html><main></main></html>", media_type="text/html"))
    with pytest.raises(SourceError) as e:
        a.search("moon", 1, languages=["en"])
    assert e.value.code == "parse_error"


def test_work_and_catalog() -> None:
    a, _ = make()
    work = a.get_work(X15)
    assert work.title == "X-15: Extending the Frontiers of Flight" and work.reading_direction == "ltr"
    assert work.description is not None and work.description.startswith("The X-15 was the ultimate")
    (unit,) = a.list_units(X15, "en").units
    assert unit.source_key == X15 and unit.unit_type == "one_shot" and unit.availability == "available"
    for bad in ("history/no-such-book", "../etc", ""):
        with pytest.raises(SourceError) as e:
            a.get_work(bad)
        assert e.value.code == "not_found"


@pytest.mark.parametrize(
    ("key", "fmt", "tail"),
    [
        (X15, "epub", "X15ExtendingFrontiersFlight-ebook.epub"),
        (CAVE, "pdf", "Cave_of_the_Winds_pdf.pdf"),  # its EPUB is on www3.nasa.gov, which is not used
        (MOON, "pdf", "governing-the-moon-sp-2024-4559-ebook.pdf"),
        (
            BOOM,
            "epub",
            "QuietingtheBoom-ebook.epub",
        ),  # the listed page is an article; the files are one link on
    ],
)
def test_book_file_prefers_epub_on_www_nasa_gov(key: str, fmt: str, tail: str) -> None:
    a, http = make()
    ref = a.book_file(key)
    assert ref.format == fmt and ref.url.startswith(f"{UP}/") and ref.url.split("?")[0].endswith(tail)
    assert all(c.url.startswith(f"{ORIGIN}/") for c in http.calls)


def test_book_file_without_a_file_is_a_capability_error() -> None:
    a, http = make()
    http.add("GET", f"{ORIGIN}/{MOON}/", FakeResponse(b"<main></main>", media_type="text/html"))
    with pytest.raises(SourceError) as e:
        a.book_file(MOON)
    assert e.value.code == "capability"


def test_fetch_book_downloads_and_checks_the_magic(tmp_path: Path) -> None:
    a, http = make()
    http.add("GET", X15_EPUB, FakeResponse(epub_bytes(tmp_path), media_type="application/octet-stream"))
    http.add("GET", CAVE_PDF, FakeResponse.from_file(FIX / "tiny.pdf", media_type="application/pdf"))
    ticket = Ticket.of(Priority.VIEW)
    for ref, magic in ((FileRef(X15_EPUB, "epub"), b"PK\x03\x04"), (FileRef(CAVE_PDF, "pdf"), b"%PDF-")):
        dest = tmp_path / "book"
        assert a.fetch_book(ref, dest, max_bytes=10**7, ticket=ticket) == dest.stat().st_size
        assert dest.read_bytes().startswith(magic)
    http.add("GET", X15_EPUB, FakeResponse(b"<html>", media_type="text/html"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(X15_EPUB, "epub"), tmp_path / "bad", max_bytes=10**7, ticket=ticket)
    assert e.value.code == "unavailable" and not (tmp_path / "bad").exists()


@pytest.mark.parametrize(
    "url",
    [
        "https://www3.nasa.gov/wp-content/uploads/a.epub",
        "http://www.nasa.gov/wp-content/uploads/a.epub",
        "https://www.nasa.gov/other/a.epub",
        "https://www.nasa.gov/wp-content/uploads/../a.epub",
        "https://www.nasa.gov/wp-content/uploads/a.mobi",
    ],
)
def test_fetch_book_refuses_other_urls(url: str, tmp_path: Path) -> None:
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(url, "epub"), tmp_path / "x", max_bytes=10, ticket=Ticket.of(Priority.VIEW))
    assert e.value.code == "forbidden_host" and http.calls == []


def test_resolve_url() -> None:
    a = NasaAdapter()
    assert a.resolve_url(f"{ORIGIN}/{X15}/") == X15
    assert a.resolve_url(f"{ORIGIN}/ebooks/") is None
    assert a.resolve_url(f"https://science.nasa.gov/{X15}/") is None


def test_fetch_cover_passes_the_ticket_and_asks_for_a_small_image() -> None:
    from io import BytesIO

    from PIL import Image

    a, http = make()
    buf = BytesIO()
    Image.new("RGB", (402, 302)).save(buf, "PNG")
    cover = f"{UP}/2023/05/x.png"
    http.add("GET", f"{cover}?w=600", FakeResponse(buf.getvalue(), media_type="image/png"))
    ticket = Ticket.of(Priority.NEAR)
    assert a.fetch_cover(cover, ticket=ticket).media_type == "image/png"
    assert http.calls[0].ticket is ticket
    with pytest.raises(SourceError):
        a.fetch_cover("https://science.nasa.gov/x.png", ticket=ticket)


def test_absent_capabilities() -> None:
    a, _ = make()
    with pytest.raises(SourceError):
        a.latest(1)
    with pytest.raises(SourceError):
        a.page_descriptor(X15, ticket=Ticket.of(Priority.VIEW))
