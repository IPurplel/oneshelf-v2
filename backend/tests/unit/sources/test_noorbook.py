from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.noorbook import NoorBookAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "noorbook"
BASE = "https://www.noor-book.com"
FILE_HOST = "files.noor-book.test"
HTML = "text/html; charset=UTF-8"

BOOK_PATH = "/كتاب-الليالي-البيضاء-دوستويفسكي-pdf"
EN_PATH = "/en/ebook-test-pdf"


def url_of(path: str) -> str:
    return BASE + quote(path, safe="/-")


def fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=HTML)


def html(body: str) -> FakeResponse:
    return FakeResponse(body=body.encode(), media_type=HTML)


def search_url(q: str, page: int = 1) -> str:
    return f"{BASE}/?search_for={quote(q)}" + ("" if page == 1 else f"&page={page}")


def make(
    routes: dict[tuple[str, str], FakeResponse] | None = None,
    *,
    file_hosts: tuple[str, ...] = (),
    clock: list[float] | None = None,
) -> tuple[NoorBookAdapter, FakeSourceHttp]:
    now = clock if clock is not None else [0.0]
    adapter = NoorBookAdapter(file_hosts=file_hosts, clock=lambda: now[0])
    http = FakeSourceHttp(routes or {}, classes=adapter.host_classes)
    adapter.bind_http(http)
    return adapter, http


PDF_LINK = f'<a class="dl" href="https://{FILE_HOST}/files/a1b2.pdf?dl=1">تحميل</a>'
PAGE_WITH_LINK = (
    '<html><head><script type="application/ld+json">'
    '{"@type":"Book","name":"عنوان","author":{"name":"مؤلف"},"inLanguage":"ar"}</script></head>'
    f"<body>{PDF_LINK}</body></html>"
)
PDF = b"%PDF-1.4\n" + b"x" * 64


# ---- identity -------------------------------------------------------------------------------
def test_info_without_file_host_has_no_book_file_and_no_files_class():
    a = NoorBookAdapter()
    assert a.info.id == "noorbook"
    assert a.info.kinds == ("book",)
    assert a.info.languages is None
    assert a.info.rating_scheme is None
    assert a.info.capabilities == {"search", "work", "catalog"}
    assert {c.name for c in a.host_classes} == {"site", "covers"}
    check_caps("noorbook", a.host_classes)


def test_info_with_file_host_adds_book_file_and_files_class():
    a = NoorBookAdapter(file_hosts=(FILE_HOST,))
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    files = next(c for c in a.host_classes if c.name == "files")
    assert files.hosts == (FILE_HOST,)
    check_caps("noorbook", a.host_classes)
    # the page class never swallows the file host
    assert next(c for c in a.host_classes if c.name == "site").hosts == defaults.NOORBOOK_HOSTS


# ---- search ---------------------------------------------------------------------------------
def test_search_maps_cards_and_skips_withdrawn_review_links():
    q = "الليالي البيضاء"
    a, http = make({("GET", search_url(q)): fx("search.html")})
    res = a.search(q, 1, languages=["ar"])
    assert http.calls[0].url == search_url(q)
    assert http.calls[0].host_classes == ("site",)
    assert http.calls[0].priority == Priority.INTERACTIVE
    assert len(res.items) == 2  # the third card links to /book/review/… (withdrawn)
    first, second = res.items
    assert first.source_key == BOOK_PATH
    assert first.title == "الليالي البيضاء"
    assert first.creator == "فيودور دوستويفسكي"
    assert first.content_type == "book"
    assert first.languages == ("ar",)
    assert first.content_rating is None
    assert first.source_url == url_of(BOOK_PATH)
    assert (
        first.cover_url == f"{BASE}/publice/covers_cache_jpg/9/9/5/a/857b3068b995a1f3abd18552397f2051.png.jpg"
    )
    assert second.source_key == "/كتاب-الليالي-البيضاء-pdf"
    assert second.creator is None
    assert res.next_page is None


def test_search_deduplicates_and_percent_decodes_hrefs():
    enc = quote(BOOK_PATH)
    card = '<div class="book-restult"><a class="img-a" href="{h}"></a><h3 itemprop="name">A</h3></div>'
    body = card.format(h=enc) + card.format(h=BOOK_PATH)
    a, _ = make({("GET", search_url("x")): html(body)})
    (item,) = a.search("x", 1, languages=[]).items
    assert item.source_key == BOOK_PATH


def test_search_foreign_cover_dropped():
    body = (
        '<div class="book-restult"><a class="img-a" href="/en/ebook-t-pdf"></a>'
        '<h3 itemprop="name">T</h3><img itemprop="image" src="https://evil.test/c.jpg"></div>'
    )
    a, _ = make({("GET", search_url("t")): html(body)})
    assert a.search("t", 1, languages=[]).items[0].cover_url is None


def test_search_next_page_only_from_a_matching_link():
    card = '<div class="book-restult"><a class="img-a" href="/en/ebook-t-pdf"></a><h3 itemprop="name">T</h3></div>'
    nxt = f'<a rel="next" href="{BASE}/?search_for=t&page=2">next</a>'
    a, _ = make({("GET", search_url("t")): html(card + nxt), ("GET", search_url("t", 2)): html(card)})
    assert a.search("t", 1, languages=[]).next_page == 2
    assert a.search("t", 2, languages=[]).next_page is None


def test_search_empty_query_makes_no_request():
    a, http = make()
    assert a.search(" ", 1, languages=[]).items == ()
    assert http.calls == []


def test_fetch_cover_charged_to_covers_and_allowlisted():
    a, http = make()
    url = f"{BASE}/publice/covers_cache_jpg/a.jpg"
    http.add("GET", url, FakeResponse(body=b"\xff\xd8\xff", media_type="image/jpeg"))
    img = a.fetch_cover(url, ticket=Ticket(Priority.INTERACTIVE))
    assert img.media_type == "image/jpeg"
    assert http.calls[0].host_classes == ("covers",)
    with pytest.raises(SourceError) as e:
        a.fetch_cover("https://evil.test/a.jpg", ticket=Ticket(Priority.INTERACTIVE))
    assert e.value.code == "forbidden_host"


# ---- resolve_url ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (url_of(BOOK_PATH), BOOK_PATH),
        (BASE + BOOK_PATH, BOOK_PATH),
        (BASE + EN_PATH, EN_PATH),
        (BASE + "/en/ebook-%D9%86%D9%88%D8%B1-pdf", "/en/ebook-نور-pdf"),
        (BASE + "/كتاب-الغريب-pdf-1613751028", "/كتاب-الغريب-pdf-1613751028"),
        (BASE + EN_PATH + "?utm=1#x", EN_PATH),
        ("http://www.noor-book.com" + EN_PATH, None),
        ("https://noor-book.com" + EN_PATH, None),
        ("https://www.noor-book.com.evil.test" + EN_PATH, None),
        (BASE + "/", None),
        (BASE + "/book/review/282966", None),
        (BASE + "/en/ebook-a/b-pdf", None),
        ("https://other.test" + EN_PATH, None),
    ],
)
def test_resolve_url_arabic_and_english_forms(url: str, expected: str | None):
    a, http = make()
    assert a.resolve_url(url) == expected
    assert http.calls == []


# ---- work -----------------------------------------------------------------------------------
def test_get_work_from_json_ld():
    a, http = make({("GET", url_of(EN_PATH)): fx("book.html")})
    w = a.get_work(EN_PATH)
    assert w.source_key == EN_PATH
    assert w.title == "White Nights"
    assert w.creator == "Dostoevsky"
    assert w.original_language == "ar"
    assert w.languages == ("ar",)
    assert w.content_type == "book"
    assert w.cover_url == f"{BASE}/publice/covers_cache_jpg/test.jpg"
    assert w.source_url == url_of(EN_PATH)
    assert http.calls[0].host_classes == ("site",)


def test_get_work_falls_back_to_og_tags():
    page = (
        '<html><head><meta property="og:title" content="كتاب"><meta property="og:image" content="/publice/c.jpg">'
        '<meta property="og:description" content="وصف"></head></html>'
    )
    a, _ = make({("GET", url_of(EN_PATH)): html(page)})
    w = a.get_work(EN_PATH)
    assert (w.title, w.description) == ("كتاب", "وصف")
    assert w.cover_url == f"{BASE}/publice/c.jpg"
    assert w.creator is None and w.languages == ()


def test_get_work_without_any_metadata_is_parse_error():
    a, _ = make({("GET", url_of(EN_PATH)): html("<html><body>nothing</body></html>")})
    with pytest.raises(SourceError) as e:
        a.get_work(EN_PATH)
    assert e.value.code == "parse_error"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "/en/../private",
        "/en/ebook-x-pdf?next=1",
        "//evil.test/en/ebook-x-pdf",
        "https://x/en/ebook-x-pdf",
    ],
)
def test_work_keys_are_book_paths_only(bad: str):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.get_work(bad)
    assert e.value.code == "not_found"
    assert http.calls == []


# ---- catalogue / book file ------------------------------------------------------------------
def test_one_external_unit_without_a_pdf_host():
    a, http = make({("GET", url_of(EN_PATH)): fx("book.html")})
    res = a.list_units(EN_PATH, "ar")
    assert res.complete is True
    (u,) = res.units
    assert u.source_key == EN_PATH
    assert u.unit_type == "one_shot"
    assert u.availability == "external"
    assert u.external_url == url_of(EN_PATH)
    assert u.title == "White Nights"
    assert [c.url for c in http.calls] == [url_of(EN_PATH)]


def test_unit_available_with_file_host_and_download_link():
    a, _ = make({("GET", url_of(EN_PATH)): html(PAGE_WITH_LINK)}, file_hosts=(FILE_HOST,))
    (u,) = a.list_units(EN_PATH, "ar").units
    assert u.availability == "available"
    assert u.external_url is None


def test_unit_external_when_file_host_configured_but_page_has_no_link():
    a, _ = make({("GET", url_of(EN_PATH)): fx("book.html")}, file_hosts=(FILE_HOST,))
    (u,) = a.list_units(EN_PATH, "ar").units
    assert u.availability == "external"


def test_download_link_on_a_foreign_host_is_ignored():
    page = '<html><body><a href="https://evil.test/x.pdf">dl</a></body></html>'
    a, _ = make({("GET", url_of(EN_PATH)): html(page)}, file_hosts=(FILE_HOST,))
    assert a.list_units(EN_PATH, "ar").units[0].availability == "external"


def test_book_file_returns_pdf_ref_from_the_page_link():
    a, _ = make({("GET", url_of(EN_PATH)): html(PAGE_WITH_LINK)}, file_hosts=(FILE_HOST,))
    ref = a.book_file(EN_PATH)
    assert ref == FileRef(url=f"https://{FILE_HOST}/files/a1b2.pdf?dl=1", format="pdf")


def test_book_file_without_capability_or_link():
    a, _ = make({("GET", url_of(EN_PATH)): fx("book.html")})
    with pytest.raises(SourceError) as e:
        a.book_file(EN_PATH)
    assert e.value.code == "capability"
    b, _ = make({("GET", url_of(EN_PATH)): fx("book.html")}, file_hosts=(FILE_HOST,))
    with pytest.raises(SourceError) as e2:
        b.book_file(EN_PATH)
    assert e2.value.code == "capability"


def _ready() -> tuple[NoorBookAdapter, FakeSourceHttp, FileRef]:
    a, http = make({("GET", url_of(EN_PATH)): html(PAGE_WITH_LINK)}, file_hosts=(FILE_HOST,))
    ref = a.book_file(EN_PATH)
    return a, http, ref


def test_fetch_book_downloads_pdf_on_files_class_with_progress(tmp_path: Path):
    a, http, ref = _ready()
    http.add("GET", ref.url, FakeResponse(body=PDF, media_type="application/pdf"))
    seen: list[tuple[int, int | None]] = []
    a.book_progress = lambda done, total: seen.append((done, total))
    n = a.fetch_book(ref, tmp_path / "b.pdf", max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert n == len(PDF)
    assert (tmp_path / "b.pdf").read_bytes() == PDF
    assert seen[-1] == (len(PDF), len(PDF))
    assert http.calls[-1].host_classes == ("files",)
    assert http.calls[-1].priority == Priority.VIEW


def test_fetch_book_refuses_html_and_keeps_no_file(tmp_path: Path):
    a, http, ref = _ready()
    http.add("GET", ref.url, FakeResponse(body=b"<html>captcha</html>", media_type=HTML))
    dest = tmp_path / "b.pdf"
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, dest, max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "unavailable" and "not a PDF" in e.value.detail
    assert not dest.exists()
    assert len(http.calls) == 2  # the page + one download: never retried with other headers
    # no longer offered for this book until the catalogue is refreshed
    with pytest.raises(SourceError) as e2:
        a.book_file(EN_PATH)
    assert e2.value.code == "capability"
    (u,) = a.list_units(EN_PATH, "ar").units
    assert u.availability == "available"
    assert a.book_file(EN_PATH) == ref


def test_flagged_book_is_external_until_refresh(tmp_path: Path):
    a, http, ref = _ready()
    http.add("GET", ref.url, FakeResponse(body=b"<html></html>", media_type=HTML))
    with pytest.raises(SourceError):
        a.fetch_book(ref, tmp_path / "b.pdf", max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    # a catalogue refresh is what clears the flag; the unit it returns is checked against the page again
    assert a.list_units(EN_PATH, "ar").units[0].availability == "available"


def test_fetch_book_over_pdf_max_bytes_is_too_large(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    a, http, ref = _ready()
    monkeypatch.setattr(defaults, "PDF_MAX_BYTES", 32)
    http.add("GET", ref.url, FakeResponse(body=PDF, media_type="application/pdf"))
    dest = tmp_path / "b.pdf"
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, dest, max_bytes=10**9, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large"
    assert not dest.exists()


def test_fetch_book_refuses_a_url_off_the_file_host(tmp_path: Path):
    a, http, _ = _ready()
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef("https://evil.test/a.pdf", "pdf"),
            tmp_path / "b.pdf",
            max_bytes=10**6,
            ticket=Ticket(Priority.VIEW),
        )
    assert e.value.code == "forbidden_host"
    assert len(http.calls) == 1


def test_fetch_book_without_capability(tmp_path: Path):
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(f"https://{FILE_HOST}/a.pdf", "pdf"),
            tmp_path / "b.pdf",
            max_bytes=1,
            ticket=Ticket(Priority.VIEW),
        )
    assert e.value.code == "capability"


def test_pages_not_supported():
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.page_descriptor("x", ticket=Ticket(Priority.VIEW))
    assert e.value.code == "capability"


# ---- status / transport (O-7) ---------------------------------------------------------------
def test_tls_failure_marks_unavailable_and_every_capability_raises_unavailable():
    a, http = make({("GET", url_of(EN_PATH)): fx("book.html")})
    assert a.status() == ("ok", None)
    http.fail(search_url("x"), "tls")
    with pytest.raises(SourceError):
        a.search("x", 1, languages=[])
    assert a.status() == ("unavailable", "tls")
    n = len(http.calls)
    for call in (
        lambda: a.search("y", 1, languages=[]),
        lambda: a.get_work(EN_PATH),
        lambda: a.list_units(EN_PATH, "ar"),
        lambda: a.fetch_cover(f"{BASE}/publice/a.jpg", ticket=Ticket(Priority.INTERACTIVE)),
    ):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "unavailable" and "tls" in e.value.detail
    assert len(http.calls) == n  # nothing is sent while the source is marked down


def test_source_is_rechecked_after_ten_minutes_by_the_next_real_request():
    clock = [0.0]
    a, http = make({("GET", url_of(EN_PATH)): fx("book.html")}, clock=clock)
    http.fail(search_url("x"), "connect")
    with pytest.raises(SourceError):
        a.search("x", 1, languages=[])
    assert a.status() == ("unavailable", "connect")
    clock[0] = 601.0
    assert a.get_work(EN_PATH).title == "White Nights"
    assert a.status() == ("ok", None)


def test_non_transport_errors_do_not_mark_the_source_down():
    a, http = make({("GET", url_of(EN_PATH)): FakeResponse(status=404)})
    with pytest.raises(SourceError) as e:
        a.get_work(EN_PATH)
    assert e.value.code == "not_found"
    assert a.status() == ("ok", None)


def test_headers_sent_by_the_adapter_are_allowlisted():
    a, http = make({("GET", url_of(EN_PATH)): fx("book.html")})
    a.get_work(EN_PATH)
    assert {k.lower() for c in http.calls for k in c.headers} <= {"accept", "referer"}


def test_configure_accepts_only_empty_settings():
    a = NoorBookAdapter()
    a.configure({})
    with pytest.raises(ValueError):
        a.configure({"x": 1})
