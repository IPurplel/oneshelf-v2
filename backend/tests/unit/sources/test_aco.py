from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import pytest

from oneshelf.sources.aco import AcoAdapter
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "aco"
BASE = "https://aco.dlib.nyu.edu"
HTML = "text/html; charset=utf-8"
KEY = "princeton_aco000379"
LO = f"https://mc.dlib.nyu.edu/files/books/{KEY}/{KEY}_lo.pdf"
ALT = unicodedata.normalize("NFC", "al- Jiyād al-nāshiṭah")
Q = "%D9%84%D8%B3%D8%A7%D9%86"  # لسان


def fx(name: str) -> FakeResponse:
    return FakeResponse.from_file(FIX / name, media_type=HTML)


def make(
    routes: dict[tuple[str, str], FakeResponse] | None = None,
) -> tuple[AcoAdapter, FakeSourceHttp]:
    a = AcoAdapter()
    http = FakeSourceHttp(routes or {}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def lisan_routes() -> dict[tuple[str, str], FakeResponse]:
    return {("GET", f"{BASE}/search?q={Q}"): fx("search_lisan.html")}


def id_routes(key: str = KEY, name: str = "search_by_id.html") -> dict[tuple[str, str], FakeResponse]:
    return {("GET", f"{BASE}/search?q={key}"): fx(name)}


def test_info_and_host_classes() -> None:
    a = AcoAdapter()
    assert a.info.id == "aco" and a.info.book_format == "pdf"
    assert a.info.capabilities == {"search", "work", "catalog", "book_file"}
    assert {c.name for c in a.host_classes} == {"site", "files"}
    check_caps("aco", a.host_classes)


def test_classes_site_for_aco_files_for_mc(tmp_path: Path) -> None:
    a, http = make(
        {**id_routes(), ("GET", LO): FakeResponse(body=b"%PDF-1.4 x", media_type="application/pdf")}
    )
    a.get_work(KEY)
    a.fetch_book(a.book_file(KEY), tmp_path / "c.pdf", max_bytes=10**6, ticket=Ticket(Priority.VIEW))
    classes = [(c.url.split("/")[2], list(c.host_classes)) for c in http.calls]
    assert classes == [("aco.dlib.nyu.edu", ["site"]), ("mc.dlib.nyu.edu", ["files"])]


def test_status_ok_when_bound_unavailable_when_not() -> None:
    assert AcoAdapter().status()[0] == "unavailable"
    a, _ = make()
    assert a.status() == ("ok", None)


def test_search_maps_arabic_title_first_english_as_alt() -> None:
    a, http = make(lisan_routes())
    res = a.search("لسان", 1, languages=["ar"])
    assert len(res.items) == 3
    first = res.items[0]
    assert first.source_key == KEY
    assert first.title == "الجياد الناشطة"
    assert first.alt_titles == (ALT,)
    assert first.creator == "خياط، يوسف"
    assert first.content_type == "book" and first.original_language == "ar" and first.languages == ("ar",)
    assert first.source_url == f"{BASE}/book/{KEY}/1"
    assert http.calls[0].priority == Priority.INTERACTIVE
    assert all(re.fullmatch(r"[a-z]+_aco\d{6}", i.source_key) for i in res.items)


def test_search_next_page_from_rel_next_and_paging_url() -> None:
    a, http = make(lisan_routes())
    assert a.search("لسان", 1, languages=["ar"]).next_page == 2
    # page 2 asks for &page=2; the fixture has rel=next to page=2, which is not page 3
    http.add("GET", f"{BASE}/search?q={Q}&page=2", fx("search_lisan.html"))
    res = a.search("لسان", 2, languages=["ar"])
    assert res.next_page is None
    assert http.calls[-1].url == f"{BASE}/search?q={Q}&page=2"


def test_search_blank_query_is_empty_without_request() -> None:
    a, http = make()
    assert a.search("  ", 1, languages=["ar"]).items == ()
    assert http.calls == []


def test_resolve_url() -> None:
    a = AcoAdapter()
    assert a.resolve_url(f"{BASE}/book/{KEY}/1") == KEY
    assert a.resolve_url(f"{BASE}/book/{KEY}") == KEY
    assert a.resolve_url(f"{BASE}/book/{KEY}/12?lang=ar") == KEY
    assert a.resolve_url(f"https://evil.example/book/{KEY}/1") is None
    assert a.resolve_url(f"{BASE}/book/not-a-key/1") is None
    assert a.resolve_url(f"{BASE}/search?q={KEY}") is None


def test_get_work_uses_single_result_search_by_id() -> None:
    a, http = make(id_routes())
    w = a.get_work(KEY)
    assert w.title == "الجياد الناشطة" and w.alt_titles == (ALT,)
    assert w.creator == "خياط، يوسف"
    assert w.reading_direction == "rtl" and w.content_type == "book"
    assert w.source_url == f"{BASE}/book/{KEY}/1"
    assert w.description and "Princeton" in w.description
    assert [c.url for c in http.calls] == [f"{BASE}/search?q={KEY}"]


def test_get_work_not_found_when_search_returns_other_item() -> None:
    a, _ = make(id_routes("nyu_aco000602"))  # the fixture answers with princeton_aco000379 only
    with pytest.raises(SourceError) as e:
        a.get_work("nyu_aco000602")
    assert e.value.code == "not_found"


def test_bad_key_is_not_found() -> None:
    a, http = make()
    for fn in (a.get_work, a.book_file):
        with pytest.raises(SourceError) as e:
            fn("../x")
        assert e.value.code == "not_found"
    assert http.calls == []


def test_list_units_available_with_lo_pdf() -> None:
    a, _ = make(id_routes())
    res = a.list_units(KEY, "ar")
    assert res.complete and len(res.units) == 1
    u = res.units[0]
    assert u.source_key == KEY and u.unit_type == "one_shot" and u.availability == "available"


def test_list_units_external_without_lo_pdf() -> None:
    html = (FIX / "search_by_id.html").read_text(encoding="utf-8")
    html = html.replace("_lo.pdf", "_x.bin")
    a, _ = make({("GET", f"{BASE}/search?q={KEY}"): FakeResponse(body=html.encode(), media_type=HTML)})
    u = a.list_units(KEY, "ar").units[0]
    assert u.availability == "external" and u.external_url == f"{BASE}/book/{KEY}/1"
    with pytest.raises(SourceError) as e:
        a.book_file(KEY)
    assert e.value.code == "capability"


def test_book_file_is_https_on_mc_host_and_one_lookup_serves_all() -> None:
    a, http = make(id_routes())
    a.get_work(KEY)
    ref = a.book_file(KEY)
    a.list_units(KEY, "ar")
    assert ref == FileRef(LO, "pdf") or (ref.url == LO and ref.format == "pdf")
    assert len(http.calls) == 1  # cached


def _dl(a: AcoAdapter, ref: FileRef, tmp_path: Path) -> int:
    return a.fetch_book(ref, tmp_path / "b.pdf", max_bytes=10**6, ticket=Ticket(Priority.VIEW))


def test_fetch_book_downloads_pdf(tmp_path: Path) -> None:
    a, _ = make({("GET", LO): FakeResponse(body=b"%PDF-1.4 body", media_type="application/pdf")})
    assert _dl(a, FileRef(LO, "pdf"), tmp_path) == 13
    assert (tmp_path / "b.pdf").read_bytes().startswith(b"%PDF-")


def test_fetch_book_refuses_non_pdf_content(tmp_path: Path) -> None:
    a, _ = make({("GET", LO): FakeResponse(body=b"<html>nope</html>", media_type="text/html")})
    with pytest.raises(SourceError):
        _dl(a, FileRef(LO, "pdf"), tmp_path)
    assert not (tmp_path / "b.pdf").exists()


@pytest.mark.parametrize(
    "url",
    [
        f"http://mc.dlib.nyu.edu/files/books/{KEY}/{KEY}_lo.pdf",
        f"https://evil.example/files/books/{KEY}/{KEY}_lo.pdf",
        f"https://aco.dlib.nyu.edu/files/books/{KEY}/{KEY}_lo.pdf",
        f"https://mc.dlib.nyu.edu/files/books/{KEY}/{KEY}_hi.pdf",
        f"https://mc.dlib.nyu.edu/files/books/{KEY}/other_aco000001_lo.pdf",
        f"https://mc.dlib.nyu.edu/files/nyupress/pdfs/{KEY}.pdf",
        f"https://mc.dlib.nyu.edu/files/books/{KEY}/{KEY}_lo.pdf?x=1",
        f"https://mc.dlib.nyu.edu:8443/files/books/{KEY}/{KEY}_lo.pdf",
    ],
)
def test_fetch_book_refuses_wrong_host_or_path(url: str, tmp_path: Path) -> None:
    a, http = make()
    with pytest.raises(SourceError) as e:
        _dl(a, FileRef(url, "pdf"), tmp_path)
    assert e.value.code == "forbidden_host" and http.calls == []


def test_fetch_book_refuses_epub_format(tmp_path: Path) -> None:
    a, _ = make()
    with pytest.raises(SourceError) as e:
        _dl(a, FileRef(LO, "epub"), tmp_path)
    assert e.value.code == "capability"


def test_down_marker_after_tls_failure_blocks_further_requests() -> None:
    now = [0.0]
    a = AcoAdapter(clock=lambda: now[0])
    http = FakeSourceHttp({}, classes=a.host_classes)
    a.bind_http(http)
    http.fail(f"{BASE}/search?q={KEY}", "tls")
    with pytest.raises(SourceError):
        a.get_work(KEY)
    assert a.status()[0] == "unavailable"
    n = len(http.calls)
    with pytest.raises(SourceError):
        a.get_work(KEY)
    assert len(http.calls) == n
