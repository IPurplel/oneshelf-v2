from __future__ import annotations

import zipfile
from pathlib import Path
from urllib.parse import quote

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.safahat import SafahatAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "safahat"
BASE = "https://www.safahat.org"
HTML = "text/html; charset=UTF-8"
BID = "24716913"
EPUB_URL = f"https://downloads.hindawi.org/books/{BID}.epub"
JPG = f"https://downloads.hindawi.org/covers/304x406/{BID}.jpg"


def fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=HTML)


def html(body: str) -> FakeResponse:
    return FakeResponse(body=body.encode(), media_type=HTML)


def search_url(q: str) -> str:
    return f"{BASE}/search/keyword/{quote(q, safe='')}/"


def make(
    routes: dict[tuple[str, str], FakeResponse] | None = None, *, files: bool = False
) -> tuple[SafahatAdapter, FakeSourceHttp]:
    a = SafahatAdapter(book_files=files)
    http = FakeSourceHttp(routes or {}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def book_routes(name: str = "book.html") -> dict[tuple[str, str], FakeResponse]:
    return {("GET", f"{BASE}/books/{BID}/"): fx(name)}


def make_epub(path: Path) -> bytes:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
    return path.read_bytes()


# ---- identity -----------------------------------------------------------------------------
def test_info_explicitly_disabled_has_no_book_file():
    a = SafahatAdapter(book_files=False)
    assert a.info.id == "safahat" and a.info.kinds == ("book",) and a.info.languages == ("ar",)
    assert a.info.book_format == "epub" and a.info.rating_scheme is None
    assert a.info.capabilities == {"search", "work", "catalog"}
    assert {c.name for c in a.host_classes} == {"site", "covers", "files", "files-other"}
    check_caps("safahat", a.host_classes)


def test_info_default_adds_book_file():
    assert SafahatAdapter().info.capabilities == {"search", "work", "catalog", "book_file"}


def test_status_without_http_is_unavailable_and_with_http_ok():
    assert SafahatAdapter().status()[0] == "unavailable"
    assert make()[0].status() == ("ok", None)


def test_latest_and_pages_are_capability_errors():
    a, _ = make()
    for call in (lambda: a.latest(1), lambda: a.page_descriptor("1", ticket=Ticket(Priority.VIEW))):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"


def test_configure_rejects_settings():
    a, _ = make()
    a.configure({})
    with pytest.raises(ValueError):
        a.configure({"x": 1})


# ---- search -------------------------------------------------------------------------------
def test_search_maps_arabic_results_from_fixture():
    q = "تاريخ"
    a, http = make({("GET", search_url(q)): fx("search.html")})
    res = a.search(q, 1, languages=["ar"])
    assert [i.source_key for i in res.items] == ["75705282", "14057418", "27197141", "71964748", "97318607"]
    first = res.items[0]
    assert first.title == "التفسير الموضوعي للقرآن الكريم" and first.creator == "حسن حنفي"
    assert res.items[1].title == "الحكم المصري في السودان ١٨٢٠–١٨٨٥"
    assert first.content_type == "book" and first.languages == ("ar",)
    assert first.source_url == f"{BASE}/books/75705282/"
    assert first.cover_url == "https://downloads.hindawi.org/covers/304x406/75705282.jpg"
    assert res.next_page is None
    assert http.calls[0].priority == Priority.INTERACTIVE and http.calls[0].host_classes == ("site",)
    assert http.calls[0].headers == {"Accept": "text/html"}


def test_search_collapses_whitespace_and_bidi_marks_in_titles():
    page = (
        "<div class='searchResults'><ul class='list'><li><a href='/books/1/'>\u202bكتاب\u00a0\n  جميل\u200f</a>"
        " <a href='/contributors/9/'> سلمى </a><a href='/contributors/8/'>رنا</a></li></ul></div>"
    )
    a, _ = make({("GET", search_url("x")): html(page)})
    (item,) = a.search("x", 1, languages=["ar"]).items
    assert item.title == "كتاب جميل" and item.creator == "سلمى، رنا"


def test_search_skips_category_links_and_duplicates():
    page = (
        "<div class='searchResults'><ul class='list'>"
        "<li><a href='/books/categories/history/'>تاريخ</a></li>"
        "<li><a href='/books/5/'>أ</a></li><li><a href='/books/5/'>أ</a></li></ul></div>"
    )
    a, _ = make({("GET", search_url("x")): html(page)})
    assert [i.source_key for i in a.search("x", 1, languages=["ar"]).items] == ["5"]


def test_search_blank_or_later_page_sends_nothing():
    a, http = make()
    assert a.search("  ", 1, languages=["ar"]).items == ()
    assert a.search("تاريخ", 2, languages=["ar"]).items == ()
    assert http.calls == []


def test_search_query_with_slash_is_fully_quoted():
    a, http = make({("GET", f"{BASE}/search/keyword/a%2Fb/"): html("<html></html>")})
    a.search("a/b", 1, languages=["ar"])
    assert http.calls[0].url.endswith("/a%2Fb/")


# ---- resolve ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url,expected",
    [
        (f"https://www.safahat.org/books/{BID}/", BID),
        (f"https://safahat.org/books/{BID}", BID),
        (f"https://www.hindawi.org/books/{BID}/", BID),
        (f"https://www.safahat.org/books/{BID}/?x=1#y", BID),
        (f"http://www.safahat.org/books/{BID}/", None),
        (f"https://evil.test/books/{BID}/", None),
        (f"https://www.safahat.org.evil.test/books/{BID}/", None),
        ("https://www.safahat.org/books/categories/history/", None),
        ("https://www.safahat.org/books/abc/", None),
        ("https://www.safahat.org:8443/books/1/", None),
        ("not a url", None),
    ],
)
def test_resolve_url(url: str, expected: str | None):
    assert SafahatAdapter().resolve_url(url) == expected


# ---- work ---------------------------------------------------------------------------------
def test_get_work_from_fixture():
    a, http = make(book_routes())
    w = a.get_work(BID)
    assert w.title == "مئذنة الجامع الأبيض في الرملة" and w.creator == "عبد الله مخلص"
    assert w.description and w.description.startswith("«وقد صار المسجد")
    assert w.cover_url == JPG and w.content_type == "book" and w.languages == ("ar",)
    assert w.original_language == "ar" and w.source_url == f"{BASE}/books/{BID}/"
    assert http.calls[0].host_classes == ("site",)


def test_svg_og_image_gives_no_cover():
    page = (
        "<html><head><meta property='og:image' content='https://downloads.hindawi.org/covers/svg/1.svg'>"
        "</head><body><article class='book'><div class='details'><h2>عنوان</h2></div></article></body></html>"
    )
    a, _ = make({("GET", f"{BASE}/books/1/"): html(page)})
    assert a.get_work("1").cover_url is None


def test_cover_on_a_foreign_host_is_dropped():
    page = (
        "<html><head><meta property='og:image' content='https://evil.test/c.jpg'></head><body>"
        "<article class='book'><div class='details'><h2>عنوان</h2></div></article></body></html>"
    )
    a, _ = make({("GET", f"{BASE}/books/1/"): html(page)})
    assert a.get_work("1").cover_url is None


def test_work_page_without_title_is_parse_error():
    a, _ = make({("GET", f"{BASE}/books/1/"): html("<html><body>nothing</body></html>")})
    with pytest.raises(SourceError) as e:
        a.get_work("1")
    assert e.value.code == "parse_error"


@pytest.mark.parametrize("key", ["", "abc", "1/../2", "1?x", "x" * 40])
def test_bad_source_key_is_not_found(key: str):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.get_work(key)
    assert e.value.code == "not_found" and http.calls == []


# ---- units --------------------------------------------------------------------------------
def test_unit_is_external_without_the_flag():
    a, _ = make(book_routes())
    res = a.list_units(BID, "ar")
    (u,) = res.units
    assert res.complete and u.source_key == BID and u.unit_type == "one_shot"
    assert u.availability == "external" and u.external_url == f"{BASE}/books/{BID}/"
    assert u.title == "مئذنة الجامع الأبيض في الرملة"


def test_unit_is_available_with_the_flag_and_an_epub_link():
    a, _ = make(book_routes(), files=True)
    (u,) = a.list_units(BID, "ar").units
    assert u.availability == "available" and u.external_url is None
    assert a.get_work(BID).source_url is None


def test_unit_unavailable_with_flag_when_page_has_no_epub_link():
    page = "<article class='book'><div class='details'><h2>ع</h2></div></article>"
    a, _ = make({("GET", f"{BASE}/books/1/"): html(page)}, files=True)
    assert a.list_units("1", "ar").units[0].availability == "unavailable"


def test_epub_link_of_another_book_or_host_is_ignored():
    page = (
        "<article class='book'><div class='details'><h2>ع</h2></div></article>"
        '<a href="https://downloads.hindawi.org/books/999.epub">x</a>'
        '<a href="https://evil.test/books/1.epub">x</a>'
    )
    a, _ = make({("GET", f"{BASE}/books/1/"): html(page)}, files=True)
    assert a.list_units("1", "ar").units[0].availability == "unavailable"


def test_signin_prompt_page_still_offers_the_epub_link_with_flag():
    a, _ = make(book_routes("book-signin.html"), files=True)
    assert a.list_units(BID, "ar").units[0].availability == "available"
    assert a.book_file(BID) == FileRef(url=EPUB_URL, format="epub")


# ---- book file ----------------------------------------------------------------------------
def test_book_file_requires_the_flag():
    a, _ = make(book_routes())
    with pytest.raises(SourceError) as e:
        a.book_file(BID)
    assert e.value.code == "capability"


def _ready(tmp_path: Path) -> tuple[SafahatAdapter, FakeSourceHttp, FileRef]:
    a, http = make(book_routes(), files=True)
    return a, http, a.book_file(BID)


def test_fetch_book_downloads_epub_on_files_class(tmp_path: Path):
    a, http, ref = _ready(tmp_path)
    epub = make_epub(tmp_path / "src.epub")
    http.add("GET", ref.url, FakeResponse(body=epub, media_type="application/epub+zip"))
    seen: list[tuple[int, int | None]] = []
    a.book_progress = lambda d, t: seen.append((d, t))
    n = a.fetch_book(ref, tmp_path / "b.epub", max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert n == len(epub) and (tmp_path / "b.epub").read_bytes() == epub
    assert seen[-1] == (len(epub), len(epub))
    assert http.calls[-1].host_classes == ("files",) and http.calls[-1].priority == Priority.VIEW


def test_fetch_book_refuses_html_body(tmp_path: Path):
    a, http, ref = _ready(tmp_path)
    http.add("GET", ref.url, FakeResponse(body=b"<html>sign in</html>", media_type=HTML))
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "unavailable" and "not an EPUB" in e.value.detail
    assert not dest.exists()
    assert len(http.calls) == 2  # the page + one download; never retried with other headers
    with pytest.raises(SourceError) as e2:
        a.book_file(BID)
    assert e2.value.code == "capability"
    assert a.list_units(BID, "ar").units[0].availability == "available"  # refresh re-checks
    assert a.book_file(BID) == ref


def test_fetch_book_too_large(tmp_path: Path):
    a, http, ref = _ready(tmp_path)
    http.add("GET", ref.url, FakeResponse(body=b"PK" + b"x" * 100, media_type="application/epub+zip"))
    dest = tmp_path / "b.epub"
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, dest, max_bytes=10, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large" and not dest.exists()


def test_fetch_book_caps_at_book_max_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    a, http, ref = _ready(tmp_path)
    monkeypatch.setattr(defaults, "BOOK_MAX_BYTES", 8)
    http.add("GET", ref.url, FakeResponse(body=b"PK" + b"x" * 100, media_type="application/epub+zip"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, tmp_path / "b.epub", max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large"


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.test/books/1.epub",
        "http://downloads.hindawi.org/books/1.epub",
        "https://downloads.hindawi.org/covers/1.epub",
        "https://downloads.hindawi.org/books/1.pdf",
    ],
)
def test_fetch_book_refuses_foreign_refs(tmp_path: Path, url: str):
    a, http = make(files=True)
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(url=url, format="epub"), tmp_path / "b", max_bytes=10**6, ticket=Ticket(Priority.VIEW)
        )
    assert e.value.code == "forbidden_host" and http.calls == []


# ---- covers -------------------------------------------------------------------------------
def test_fetch_cover_charged_to_covers_class():
    a, http = make({("GET", JPG): FakeResponse(body=b"\xff\xd8\xff", media_type="image/jpeg")})
    img = a.fetch_cover(JPG, ticket=Ticket(Priority.INTERACTIVE))
    assert img.data == b"\xff\xd8\xff" and img.media_type == "image/jpeg"
    assert http.calls[0].host_classes == ("covers",)


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.test/covers/1.jpg",
        "https://downloads.hindawi.org/books/1.epub",
        "https://downloads.hindawi.org/covers/svg/270x360/1.svg",
    ],
)
def test_fetch_cover_refuses_other_hosts_paths_and_svg(url: str):
    a, http = make()
    with pytest.raises(SourceError):
        a.fetch_cover(url, ticket=Ticket(Priority.INTERACTIVE))
    assert http.calls == []


# ---- availability / transport -------------------------------------------------------------
def test_tls_failure_marks_source_down_then_recovers():
    now = [0.0]
    a = SafahatAdapter(clock=lambda: now[0])
    http = FakeSourceHttp({("GET", search_url("x")): html("<html></html>")}, classes=a.host_classes)
    a.bind_http(http)
    http.fail(search_url("x"), "tls")
    with pytest.raises(SourceError):
        a.search("x", 1, languages=["ar"])
    assert a.status()[0] == "unavailable"
    n = len(http.calls)
    with pytest.raises(SourceError):
        a.search("x", 1, languages=["ar"])
    assert len(http.calls) == n  # nothing sent while down
    now[0] = 10_000.0
    http._failures.clear()  # noqa: SLF001
    a.search("x", 1, languages=["ar"])
    assert a.status() == ("ok", None)


def test_refused_search_marks_source_down():
    # live 2026-12-23: Safahat answered its search with 403 while /api/sources still said "ok"
    now = [0.0]
    a = SafahatAdapter(clock=lambda: now[0])
    refused = FakeResponse(body=b"Forbidden", media_type=HTML, status=403)
    http = FakeSourceHttp({("GET", search_url("x")): refused}, classes=a.host_classes)
    a.bind_http(http)
    with pytest.raises(SourceError):
        a.search("x", 1, languages=["ar"])
    assert a.status() == ("unavailable", "refused")
    n = len(http.calls)
    with pytest.raises(SourceError):
        a.search("x", 1, languages=["ar"])
    assert len(http.calls) == n  # nothing sent while down
    now[0] = 10_000.0
    http.routes[("GET", search_url("x"))] = html("<html></html>")
    a.search("x", 1, languages=["ar"])
    assert a.status() == ("ok", None)


# ---- bounded memory (phase-2 LATER 3) ----------------------------------------------------------
def test_remembered_sets_are_bounded():
    from oneshelf.sources import safahat

    a, _ = make(files=True)
    for i in range(safahat._MAX_REMEMBERED * 2):
        a._remember_ref(f"https://downloads.hindawi.org/books/{i}.epub", str(i))
        a._remember_no_file(str(i))
    assert len(a._ref_book) <= safahat._MAX_REMEMBERED and len(a._no_file) <= safahat._MAX_REMEMBERED
    last = safahat._MAX_REMEMBERED * 2 - 1
    assert str(last) in a._no_file and f"https://downloads.hindawi.org/books/{last}.epub" in a._ref_book
    assert "0" not in a._no_file
