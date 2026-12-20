from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.standardebooks import StandardEbooksAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "standardebooks"
BASE = "https://standardebooks.org"
HTML = "text/html; charset=utf-8"
KEY = "arthur-conan-doyle/the-adventures-of-sherlock-holmes"
EPUB_URL = (
    f"{BASE}/ebooks/{KEY}/downloads/arthur-conan-doyle_the-adventures-of-sherlock-holmes.epub?source=download"
)


def fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=HTML)


def search_url(q: str, page: int = 1) -> str:
    return f"{BASE}/ebooks?query={q}&page={page}&per-page={defaults.STANDARDEBOOKS_SEARCH_PER_PAGE}"


def epub_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
    return buf.getvalue()


def make(
    routes: dict[tuple[str, str], FakeResponse] | None = None,
) -> tuple[StandardEbooksAdapter, FakeSourceHttp]:
    a = StandardEbooksAdapter()
    http = FakeSourceHttp(routes or {}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def test_info_and_host_classes():
    a = StandardEbooksAdapter()
    assert a.info.id == "standardebooks"
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert a.info.book_format == "epub"
    assert {c.name for c in a.host_classes} == {"site", "images"}
    check_caps("standardebooks", a.host_classes)


def test_status_ok_when_bound_unavailable_when_not():
    assert StandardEbooksAdapter().status()[0] == "unavailable"
    a, _ = make()
    assert a.status() == ("ok", None)


def test_search_maps_books_and_skips_non_book_links():
    a, http = make({("GET", search_url("sherlock")): fx("search.html")})
    res = a.search("sherlock", 1, languages=["en"])
    assert http.calls[0].url == search_url("sherlock")
    assert http.calls[0].host_classes == ("site",)
    assert http.calls[0].priority == Priority.INTERACTIVE
    assert http.calls[0].headers["Accept"] == "text/html"
    assert [i.source_key for i in res.items] == [
        KEY,
        "arthur-conan-doyle/the-hound-of-the-baskervilles",
        "fyodor-dostoevsky/crime-and-punishment/constance-garnett",
    ]
    first = res.items[0]
    assert first.title == "The Adventures of Sherlock Holmes"
    assert first.creator == "Arthur Conan Doyle"
    assert first.content_type == "book"
    assert first.languages == ("en",)
    assert first.source_url == f"{BASE}/ebooks/{KEY}"
    assert first.cover_url == (
        f"{BASE}/images/covers/arthur-conan-doyle_the-adventures-of-sherlock-holmes/aaaa1111/cover@2x.jpg"
    )
    assert res.next_page == 2


def test_search_last_page_has_no_next():
    a, _ = make({("GET", search_url("sherlock", 2)): fx("search-page2.html")})
    res = a.search("sherlock", 2, languages=[])
    assert [i.source_key for i in res.items] == ["edgar-allan-poe/short-fiction"]
    assert res.next_page is None


def test_search_empty_results_and_blank_query():
    a, http = make({("GET", search_url("zzzz")): fx("search-empty.html")})
    assert a.search("zzzz", 1, languages=[]).items == ()
    assert a.search("   ", 1, languages=[]).items == ()
    assert len(http.calls) == 1


def test_search_query_is_url_encoded():
    a, http = make({("GET", search_url("war%20%26%20peace")): fx("search-empty.html")})
    a.search("war & peace", 1, languages=[])
    assert http.calls[0].url == search_url("war%20%26%20peace")


def test_resolve_url_roundtrips_multi_segment_keys():
    a, _ = make()
    assert a.resolve_url(f"{BASE}/ebooks/{KEY}") == KEY
    k3 = "fyodor-dostoevsky/crime-and-punishment/constance-garnett"
    assert a.resolve_url(f"{BASE}/ebooks/{k3}/") == k3
    assert a.resolve_url(f"{BASE}/ebooks/{k3}?x=1#y") == k3


@pytest.mark.parametrize(
    "url",
    [
        f"http://standardebooks.org/ebooks/{KEY}",
        f"https://evil.example/ebooks/{KEY}",
        f"{BASE}/ebooks/arthur-conan-doyle",
        f"{BASE}/ebooks/{KEY}/downloads/x.epub",
        f"{BASE}/ebooks/{KEY}/text/chapter-1",
        f"{BASE}:8443/ebooks/{KEY}",
        f"{BASE}/ebooks/../etc/passwd",
        "not a url",
    ],
)
def test_resolve_url_rejects(url):
    a, _ = make()
    assert a.resolve_url(url) is None


def test_get_work_from_ebook_page():
    a, http = make({("GET", f"{BASE}/ebooks/{KEY}"): fx("ebook.html")})
    w = a.get_work(KEY)
    assert http.calls[0].host_classes == ("site",)
    assert w.source_key == KEY
    assert w.title == "The Adventures of Sherlock Holmes"
    assert w.creator == "Arthur Conan Doyle"
    assert w.content_type == "book"
    assert w.original_language == "en"
    assert w.description == "Twelve cases of Sherlock Holmes, as told by Dr. Watson. Second paragraph."
    assert w.cover_url == (
        f"{BASE}/images/covers/arthur-conan-doyle_the-adventures-of-sherlock-holmes/bbbb2222/cover@2x.jpg"
    )
    assert w.source_url == f"{BASE}/ebooks/{KEY}"


def test_invalid_keys_are_not_found_without_a_request():
    a, http = make()
    for bad in ("", "a", "a/downloads", "a/b/c/d/e", "../x/y", "a/b?x=1", "A/B"):
        with pytest.raises(SourceError) as e:
            a.get_work(bad)
        assert e.value.code == "not_found"
    assert http.calls == []


def test_list_units_one_available_one_shot():
    a, _ = make({("GET", f"{BASE}/ebooks/{KEY}"): fx("ebook.html")})
    seen: list[int] = []
    res = a.list_units(KEY, "en", progress=lambda u: seen.append(len(u)) or True)
    assert res.complete
    (u,) = res.units
    assert (u.source_key, u.unit_type, u.availability, u.external_url) == (KEY, "one_shot", "available", None)
    assert seen == [1]


def test_list_units_external_without_epub_link():
    a, _ = make({("GET", f"{BASE}/ebooks/{KEY}"): fx("ebook-no-epub.html")})
    (u,) = a.list_units(KEY, "en").units
    assert u.availability == "external"
    assert u.external_url == f"{BASE}/ebooks/{KEY}"


def test_book_file_picks_compatible_epub_not_advanced_not_foreign():
    a, http = make({("GET", f"{BASE}/ebooks/{KEY}"): fx("ebook.html")})
    ref = a.book_file(KEY)
    assert ref == FileRef(url=EPUB_URL, format="epub")
    assert "_advanced" not in ref.url and "kepub" not in ref.url
    assert http.calls[0].host_classes == ("site",)


def test_book_file_without_link_is_capability_error():
    a, _ = make({("GET", f"{BASE}/ebooks/{KEY}"): fx("ebook-no-epub.html")})
    with pytest.raises(SourceError) as e:
        a.book_file(KEY)
    assert e.value.code == "capability"


def test_fetch_book_downloads_epub_on_site_class(tmp_path):
    data = epub_bytes()
    a, http = make({("GET", EPUB_URL): FakeResponse(body=data, media_type="application/epub+zip")})
    dest = tmp_path / "b.epub"
    n = a.fetch_book(
        FileRef(EPUB_URL, "epub"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.VIEW)
    )
    assert n == len(data) and dest.read_bytes() == data
    assert http.calls[0].host_classes == ("site",)
    assert http.calls[0].priority == Priority.VIEW


def test_download_answering_html_is_unavailable(tmp_path):
    a, _ = make({("GET", EPUB_URL): FakeResponse(body=b"<html>thank you</html>", media_type=HTML)})
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(EPUB_URL, "epub"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.VIEW)
        )
    assert e.value.code == "unavailable"
    assert not dest.exists()


def test_fetch_book_refuses_foreign_host_and_pdf_ref(tmp_path):
    a, http = make()
    t = Ticket(Priority.VIEW)
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef("https://evil.example/a.epub", "epub"), tmp_path / "x", max_bytes=10, ticket=t)
    assert e.value.code == "forbidden_host"
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(EPUB_URL, "pdf"), tmp_path / "x", max_bytes=10, ticket=t)
    assert e.value.code == "capability"
    assert http.calls == []


def test_fetch_cover_uses_images_class_and_allowlist():
    url = f"{BASE}/images/covers/a_b/aaaa1111/cover@2x.jpg"
    a, http = make({("GET", url): FakeResponse(body=b"\xff\xd8\xff", media_type="image/jpeg")})
    img = a.fetch_cover(url, ticket=Ticket(Priority.NEAR))
    assert img.data == b"\xff\xd8\xff"
    assert http.calls[0].host_classes == ("images",)
    with pytest.raises(SourceError) as e:
        a.fetch_cover("https://evil.example/c.jpg", ticket=Ticket(Priority.NEAR))
    assert e.value.code == "forbidden_host"


def test_latest_and_pages_are_capability_errors(tmp_path):
    a, _ = make()
    t = Ticket(Priority.VIEW)
    with pytest.raises(SourceError) as e:
        a.latest(1)
    assert e.value.code == "capability"
    with pytest.raises(SourceError) as e:
        a.page_descriptor(KEY, ticket=t)
    assert e.value.code == "capability"


def test_transport_failure_marks_down_then_recovers():
    now = [0.0]
    a = StandardEbooksAdapter(clock=lambda: now[0])
    http = FakeSourceHttp({("GET", search_url("a")): fx("search-empty.html")}, classes=a.host_classes)
    a.bind_http(http)
    http.fail(search_url("a"), "connect")
    with pytest.raises(SourceError):
        a.search("a", 1, languages=[])
    assert a.status()[0] == "unavailable"
    n = len(http.calls)
    with pytest.raises(SourceError):
        a.search("a", 1, languages=[])
    assert len(http.calls) == n  # nothing sent while down
    http._failures.clear()
    now[0] = 1000.0
    a.search("a", 1, languages=[])
    assert a.status() == ("ok", None)


@pytest.mark.parametrize(
    "path",
    [
        "/ebooks/arthur-conan-doyle/the-adventures-of-sherlock-holmes",
        "/ebooks/arthur-conan-doyle/the-adventures-of-sherlock-holmes/downloads/",
        "/ebooks/arthur-conan-doyle/the-adventures-of-sherlock-holmes/downloads/x.kepub",
        "/ebooks/arthur-conan-doyle/the-adventures-of-sherlock-holmes/downloads/../../../opds",
        "/ebooks/a/b/text/single-page",
        "/feeds/opds/all",
        "/images/covers/a.epub",
        "/ebooks/a/b/downloads/x.epub/extra",
        "/ebooks/downloads/x.epub",
        "/downloads/x.epub",
    ],
)
def test_fetch_book_refuses_other_paths(tmp_path, path):
    a, http = make({("GET", BASE + path): FakeResponse(body=epub_bytes(), media_type="application/epub+zip")})
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(BASE + path, "epub"),
            tmp_path / "b",
            max_bytes=defaults.BOOK_MAX_BYTES,
            ticket=Ticket(Priority.VIEW),
        )
    assert e.value.code == "forbidden_host"
    assert http.calls == [] and not (tmp_path / "b").exists()
