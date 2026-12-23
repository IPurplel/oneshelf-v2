from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from oneshelf.reader.epub import parse_book
from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.letsread import LetsReadAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "letsread"
API = "https://www.letsreadasia.org/api"
EN = "4846240843956224"
UR = "5732871486570496"
GRUMPY = "52d3b2f3-ae28-40ce-8e54-7b72d506fcd0"
KEY = f"{EN}/{GRUMPY}"
PREVIEW = f"{API}/v5/book/preview/language/{EN}/book/{GRUMPY}?signLanguage=false"
EPUB = json.loads((FIX / "preview-en.json").read_text(encoding="utf-8"))["epubUrl"]
COVER = json.loads((FIX / "preview-en.json").read_text(encoding="utf-8"))["coverImageUrl"]


def search_url(query: str, lid: str = EN, cursor: str = "") -> str:
    return f"{API}/book/elastic/search/?searchText={quote(query, safe='')}&lId={lid}&limit=20&cursor={cursor}"


def fx(name: str, media: str = "application/json") -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media)


def make(extra: dict[str, FakeResponse] | None = None) -> tuple[LetsReadAdapter, FakeSourceHttp]:
    routes = {
        search_url("tree"): fx("search-en-p1.json"),
        search_url("tree", cursor="1"): fx("search-en-last.json"),
        search_url("tree", UR): fx("search-ur.json"),
        search_url("grumpy tree"): fx("search-en-grumpy.json"),
        search_url("zzzz"): fx("search-empty.json"),
        PREVIEW: fx("preview-en.json"),
        EPUB: fx("book.epub", "application/epub+zip"),
        COVER: fx("cover.jpg", "image/jpeg"),
        **(extra or {}),
    }
    a = LetsReadAdapter()
    http = FakeSourceHttp({("GET", u): r for u, r in routes.items()}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def code(fn: Any) -> str:
    with pytest.raises(SourceError) as e:
        fn()
    return e.value.code


def preview(**changes: Any) -> dict[str, FakeResponse]:
    data = json.loads((FIX / "preview-en.json").read_text(encoding="utf-8"))
    data.update(changes)
    return {PREVIEW: FakeResponse.json(data)}


def ticket() -> Ticket:
    return Ticket(Priority.INTERACTIVE)


def test_info_and_host_classes() -> None:
    a, _ = make()
    assert a.info.kinds == ("book",) and a.info.book_format == "epub"
    assert a.info.languages is not None and a.info.languages[0] == "en"
    assert {"ne", "id", "th", "ur", "bn", "vi"} <= set(a.info.languages) and "ar" not in a.info.languages
    assert {c.name for c in a.host_classes} == {"api", "files"}
    # the bare host redirects robots.txt to www: it is never contacted
    assert "letsreadasia.org" not in defaults.LETSREAD_HOSTS
    check_caps("letsread", a.host_classes)


def test_search_maps_books_and_pages() -> None:
    a, http = make()
    res = a.search("tree", 1, languages=["ar", "en"])
    first = res.items[0]
    assert first.source_key == KEY and first.title == "The Grumpy Tree"
    assert first.content_type == "book" and first.languages == ("en",)
    assert first.cover_url == COVER and "CC-BY-NC-4.0" in (first.description or "")
    assert first.source_url == f"https://www.letsreadasia.org/book/{GRUMPY}?bookLang={EN}"
    assert res.next_page == 2
    assert [c.url for c in http.calls] == [search_url("tree")]
    assert http.calls[0].host_classes == ("api",) and http.calls[0].priority == Priority.INTERACTIVE
    last = a.search("tree", 2, languages=["en"])
    assert last.next_page is None and len(last.items) == 1


def test_search_queries_each_profile_language_the_source_has() -> None:
    a, _ = make()
    res = a.search("tree", 1, languages=["ur", "en-GB"])
    assert [i.languages for i in res.items][:2] == [("ur",), ("en",)]
    assert res.next_page == 2


def test_search_without_query_or_a_known_language_sends_nothing() -> None:
    a, http = make()
    for query, langs in (("", ["en"]), ("tree", ["ar"]), ("tree", ["fr", "ar"])):
        assert a.search(query, 1, languages=langs).items == ()
    assert http.calls == []
    assert a.search("zzzz", 1, languages=[]).items == ()  # no preference: English


def test_search_rejects_an_unexpected_answer() -> None:
    a, _ = make({search_url("tree"): FakeResponse.json({"error": {"message": "x"}})})
    assert code(lambda: a.search("tree", 1, languages=["en"])) == "parse_error"


def test_work_credits_and_licence() -> None:
    a, _ = make()
    work = a.get_work(KEY)
    assert work.title == "The Grumpy Tree" and work.languages == ("en",)
    assert work.reading_direction == "ltr" and work.creator == "Clarence Dass"
    text = work.description or ""
    assert "In a forest" in text and "Licence: CC-BY-NC-4.0" in text
    assert "Illustrator: Clarence Dass" in text and "The Asia Foundation - Let's Read" in text


def test_unit_and_book_file() -> None:
    a, _ = make()
    (unit,) = a.list_units(KEY, "en").units
    assert unit.source_key == KEY and unit.availability == "available" and unit.unit_type == "one_shot"
    assert a.book_file(KEY) == FileRef(url=EPUB, format="epub")


def test_fetch_book_gives_a_readable_epub(tmp_path: Path) -> None:
    a, http = make()
    dest = tmp_path / "b.epub"
    size = a.fetch_book(a.book_file(KEY), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=ticket())
    assert size == dest.stat().st_size and http.calls[-1].host_classes == ("files",)
    with zipfile.ZipFile(dest) as z:
        assert parse_book(z)["direction"] == "ltr"


def test_fetch_book_refuses_other_hosts_and_non_epubs(tmp_path: Path) -> None:
    a, http = make({EPUB: FakeResponse(body=b"<html>", media_type="text/html")})
    dest = tmp_path / "b.epub"

    def fetch(url: str) -> str:
        ref = FileRef(url=url, format="epub")
        return code(lambda: a.fetch_book(ref, dest, max_bytes=1000, ticket=ticket()))

    for url in (
        "https://example.org/lets-read-asia/x.epub",
        "https://storage.googleapis.com/other-bucket/x.epub",
        "https://storage.googleapis.com/lets-read-asia/%2e%2e/other-bucket/x.epub",
        "https://storage.googleapis.com/lets-read-asia/x.epub?x=1",
    ):
        assert fetch(url) == "forbidden_host"
    assert http.calls == []
    assert fetch(EPUB) == "unavailable" and not dest.exists()


def test_book_without_epub_is_external() -> None:
    a, _ = make(preview(epubUrl=None))
    (unit,) = a.list_units(KEY, "en").units
    assert unit.availability == "external"
    assert unit.external_url == f"https://www.letsreadasia.org/book/{GRUMPY}?bookLang={EN}"
    assert code(lambda: a.book_file(KEY)) == "capability"


def test_missing_book_and_bad_keys() -> None:
    a, http = make({PREVIEW: FakeResponse(body=b"{}", status=404)})
    assert code(lambda: a.get_work(KEY)) == "not_found"
    http.calls.clear()
    for key in ("", GRUMPY, f"{EN}/../x", f"abc/{GRUMPY}", f"{EN}/a?b"):
        assert code(lambda k=key: a.get_work(k)) == "not_found"
    assert http.calls == []


def test_resolve_url() -> None:
    a, _ = make()
    assert a.resolve_url(f"https://www.letsreadasia.org/book/{GRUMPY}?bookLang={EN}") == KEY
    assert a.resolve_url(f"https://letsreadasia.org/book/{GRUMPY}") == KEY
    assert a.resolve_url("https://www.letsreadasia.org/book/the-grumpy-tree") is None
    assert a.resolve_url(f"https://example.org/book/{GRUMPY}") is None


def test_cover() -> None:
    a, http = make()
    assert a.fetch_cover(COVER, ticket=ticket()).media_type == "image/jpeg"
    assert http.calls[-1].host_classes == ("files",)
    assert (
        code(lambda: a.fetch_cover("https://lh3.googleusercontent.com/x", ticket=ticket()))
        == "forbidden_host"
    )


def test_pages_and_latest_are_not_offered() -> None:
    a, _ = make()
    assert code(lambda: a.latest(1)) == "capability"
    assert code(lambda: a.page_descriptor(KEY, ticket=ticket())) == "capability"
