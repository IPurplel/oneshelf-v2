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
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    assert a.info.book_format == "epub"
    assert {c.name for c in a.host_classes} == {"site", "images", "source"}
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


REPO = "arthur-conan-doyle_the-adventures-of-sherlock-holmes"
ZIP_URL = f"https://codeload.github.com/standardebooks/{REPO}/zip/refs/heads/master"
ZIP_REF = FileRef(url=ZIP_URL, format="epub")


def source_zip(*, mimetype: bool = True, extra: dict[str, bytes] | None = None) -> bytes:
    """A GitHub archive of a Standard Ebooks repository: the unpacked EPUB sits under ``src/``."""
    root = f"{REPO}-master/"
    files: dict[str, bytes] = {
        "LICENSE.md": b"CC0",
        "images/cover.jpg": b"\xff\xd8\xff",
        "src/META-INF/container.xml": b"<container/>",
        "src/epub/content.opf": b"<package/>",
        "src/epub/text/chapter-1.xhtml": b"<html/>",
    }
    if mimetype:
        files["src/mimetype"] = b"application/epub+zip"
    files.update(extra or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(root, b"")
        for name, data in files.items():
            z.writestr(root + name, data)
    return buf.getvalue()


def fetch(a: StandardEbooksAdapter, dest: Path, ref: FileRef = ZIP_REF) -> int:
    return a.fetch_book(ref, dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.VIEW))


def test_book_file_is_the_github_source_of_a_released_book():
    # live 2026-12-23: the site's .epub link answers a donation page for anonymous clients (feeds are a paid
    # benefit), so the book comes from the CC0 source repository Standard Ebooks publishes on GitHub
    a, http = make({("GET", f"{BASE}/ebooks/{KEY}"): fx("ebook.html")})
    assert a.book_file(KEY) == ZIP_REF
    assert http.calls[0].host_classes == ("site",)


def test_book_file_names_the_repository_of_a_translated_book():
    key = "leo-tolstoy/war-and-peace/louise-maude_aylmer-maude"
    page = (FIX / "ebook.html").read_bytes().replace(KEY.encode(), key.encode())
    a, _ = make({("GET", f"{BASE}/ebooks/{key}"): FakeResponse(body=page, media_type=HTML)})
    repo = "leo-tolstoy_war-and-peace_louise-maude_aylmer-maude"
    assert a.book_file(key).url == f"https://codeload.github.com/standardebooks/{repo}/zip/refs/heads/master"


def test_book_file_without_link_is_capability_error():
    a, _ = make({("GET", f"{BASE}/ebooks/{KEY}"): fx("ebook-no-epub.html")})
    with pytest.raises(SourceError) as e:
        a.book_file(KEY)
    assert e.value.code == "capability"


def test_fetch_book_repacks_the_source_as_an_epub(tmp_path):
    a, http = make({("GET", ZIP_URL): FakeResponse(body=source_zip(), media_type="application/zip")})
    dest = tmp_path / "b.epub"
    n = fetch(a, dest)
    assert n == dest.stat().st_size
    assert http.calls[0].host_classes == ("source",)
    assert http.calls[0].priority == Priority.VIEW
    with zipfile.ZipFile(dest) as z:
        infos = z.infolist()
        assert infos[0].filename == "mimetype" and infos[0].compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"application/epub+zip"
        assert sorted(i.filename for i in infos[1:]) == [
            "META-INF/container.xml",
            "epub/content.opf",
            "epub/text/chapter-1.xhtml",
        ]
    assert dest.read_bytes()[:4] == b"PK\x03\x04"


@pytest.mark.parametrize(
    "body",
    [
        b"<html>not a zip</html>",
        source_zip(mimetype=False),
        source_zip(extra={"src/../../evil.xhtml": b"x"}),
    ],
)
def test_fetch_book_refuses_bad_archives(tmp_path, body):
    a, _ = make({("GET", ZIP_URL): FakeResponse(body=body, media_type="application/zip")})
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        fetch(a, dest)
    assert e.value.code == "unavailable"
    assert not dest.exists()
    assert list(tmp_path.iterdir()) == []


def test_fetch_book_refuses_an_archive_that_unpacks_too_large(tmp_path, monkeypatch):
    monkeypatch.setattr(defaults, "BOOK_MAX_BYTES", 2_000)
    big = source_zip(extra={"src/epub/text/big.xhtml": b"a" * 5_000})
    a, _ = make({("GET", ZIP_URL): FakeResponse(body=big, media_type="application/zip")})
    with pytest.raises(SourceError) as e:
        fetch(a, tmp_path / "b.epub")
    assert e.value.code == "too_large"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "url",
    [
        EPUB_URL,
        "https://codeload.github.com/someone-else/x/zip/refs/heads/master",
        "https://codeload.github.com/standardebooks/web/zip/refs/heads/master",
        "https://codeload.github.com/standardebooks/a_b/tar.gz/refs/heads/master",
        "https://github.com/standardebooks/a_b/archive/refs/heads/master.zip",
    ],
)
def test_fetch_book_only_takes_standardebooks_book_sources(tmp_path, url):
    a, http = make({("GET", url): FakeResponse(body=source_zip(), media_type="application/zip")})
    with pytest.raises(SourceError) as e:
        fetch(a, tmp_path / "b", FileRef(url, "epub"))
    assert e.value.code == "forbidden_host"
    assert http.calls == []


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


def latest_url(page: int = 1) -> str:
    return f"{BASE}/ebooks?sort=newest&page={page}&per-page={defaults.STANDARDEBOOKS_SEARCH_PER_PAGE}"


def test_latest_is_the_ebooks_list_sorted_newest_first():
    a, http = make({("GET", latest_url()): fx("latest.html")})
    res = a.latest(1)
    [call] = http.calls
    assert call.url == latest_url() and call.priority == Priority.INTERACTIVE
    assert call.host_classes == ("site",)
    assert [i.source_key for i in res.items] == [
        KEY,
        "arthur-conan-doyle/the-hound-of-the-baskervilles",
        "fyodor-dostoevsky/crime-and-punishment/constance-garnett",
    ]
    first = res.items[0]
    assert first.title == "The Adventures of Sherlock Holmes" and first.creator == "Arthur Conan Doyle"
    assert first.cover_url and first.cover_url.startswith(f"{BASE}/images/covers/")
    assert res.next_page == 2


def test_latest_forwards_the_ticket():
    a, http = make({("GET", latest_url(2)): fx("search-page2.html")})
    res = a.latest(2, ticket=Ticket(Priority.BACKGROUND))
    assert http.calls[0].priority == Priority.BACKGROUND
    assert res.next_page is None  # no rel=next link


def test_latest_page_bounds():
    last = defaults.LATEST_MAX_PAGE
    a, http = make({("GET", latest_url(last)): fx("latest.html")})
    assert a.latest(last).next_page is None  # the page has a next link, the latest list stops here
    assert a.latest(0).items == () and a.latest(last + 1).items == ()
    assert len(http.calls) == 1


def test_pages_are_capability_errors(tmp_path):
    a, _ = make()
    t = Ticket(Priority.VIEW)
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
