from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.archive import ArchiveAdapter
from oneshelf.sources.base import FileRef, Priority, SearchResult, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "archive"
BASE = "https://archive.org"
ID = "taalam-altadawul-hisham-ramadan"
PDF_NAME = "تعلم التداول.pdf"
PDF_URL = f"{BASE}/download/{ID}/{quote(PDF_NAME)}"
TAIL = (
    " AND mediatype:texts AND (licenseurl:*creativecommons.org* OR licenseurl:*publicdomain*)"
    " AND NOT collection:(inlibrary OR printdisabled OR lendinglibrary OR internetarchivebooks)"
)
FL = "&fl[]=identifier&fl[]=title&fl[]=creator&fl[]=language&fl[]=licenseurl&fl[]=description"


def search_url(q: str, page: int = 1) -> str:
    return (
        f"{BASE}/advancedsearch.php?q={quote(q, safe='')}{FL}"
        f"&rows={defaults.ARCHIVE_SEARCH_ROWS}&page={page}&output=json"
    )


def meta() -> dict[str, Any]:
    return json.loads((FIX / "metadata.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def meta_resp(m: dict[str, Any]) -> FakeResponse:
    return FakeResponse.json(m)


def make(routes: dict[tuple[str, str], FakeResponse] | None = None) -> tuple[ArchiveAdapter, FakeSourceHttp]:
    a = ArchiveAdapter()
    http = FakeSourceHttp(routes or {}, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def with_meta(m: dict[str, Any]) -> tuple[ArchiveAdapter, FakeSourceHttp]:
    return make({("GET", f"{BASE}/metadata/{ID}"): meta_resp(m)})


def test_info_and_host_classes():
    a = ArchiveAdapter()
    assert a.info.id == "archive" and a.info.book_format == "pdf"
    assert {c.name for c in a.host_classes} == {"api", "covers", "download", "files"}
    check_caps("archive", a.host_classes)
    assert a.status()[0] == "unavailable"


def test_search_builds_query_language_licence_and_exclusions():
    q = '("تداول")' + TAIL + " AND language:(ara OR eng)"
    a, http = make({("GET", search_url(q)): FakeResponse(path=FIX / "search.json")})
    res = a.search("تداول", 1, languages=["ar", "en"])
    assert http.calls[0].host_classes == ("api",)
    assert http.calls[0].priority == Priority.INTERACTIVE
    assert [i.source_key for i in res.items] == ["harmonic-trading", "20260710_20260710_2327", "hum_925"]


def test_search_maps_listing_and_next_page():
    q = '("x")' + TAIL
    a, _ = make({("GET", search_url(q)): FakeResponse(path=FIX / "search.json")})
    res = a.search("x", 1, languages=["xx"])  # unknown language: no language clause
    first = res.items[2]
    assert first.content_type == "book" and first.languages == ("ar",)
    assert first.source_url == f"{BASE}/details/hum_925"
    assert first.cover_url == f"{BASE}/services/img/hum_925"
    assert res.items[0].creator is None and res.items[0].languages == ("en",)
    assert res.next_page == 2  # numFound 61 > 24


def test_search_last_page_and_page_cap():
    q = '("x")' + TAIL
    a, http = make({("GET", search_url(q, 3)): FakeResponse(path=FIX / "search.json")})
    assert a.search("x", 3, languages=[]).next_page is None  # 3*24 >= 61
    assert a.search("x", defaults.ARCHIVE_MAX_PAGE + 1, languages=[]).items == ()
    assert len(http.calls) == 1


def test_search_blank_query_sends_nothing():
    a, http = make()
    assert a.search("  ", 1, languages=["ar"]).items == ()
    assert http.calls == []


@pytest.mark.parametrize(
    ("user", "expected"),
    [
        ("title:x OR *", '("title:x" AND "OR" AND "*")'),
        ('say "hi" \\ there', '("say" AND "hi" AND "there")'),
        ("a)) OR (collection:inlibrary", '("a))" AND "OR" AND "(collection:inlibrary")'),
    ],
)
def test_user_input_cannot_inject_lucene_syntax(user, expected):
    q = expected + TAIL
    a, http = make({("GET", search_url(q)): FakeResponse(path=FIX / "search.json")})
    a.search(user, 1, languages=[])
    assert http.calls[0].url == search_url(q)


def test_licence_and_exclusions_always_present_even_for_odd_input():
    a, http = make()
    http.add("GET", search_url('("-")' + TAIL), FakeResponse(path=FIX / "search.json"))
    a.search("-", 1, languages=[])
    url = http.calls[0].url
    assert "licenseurl" in url and "inlibrary" in url


def test_get_work_maps_metadata_and_rtl():
    a, http = with_meta(meta())
    w = a.get_work(ID)
    assert http.calls[0].host_classes == ("api",)
    assert w.title == "تعلم التداول" and w.creator == "Hisham Ramadan"
    assert w.reading_direction == "rtl" and w.languages == ("ar",) and w.original_language == "ar"
    assert w.cover_url == f"{BASE}/services/img/{ID}"
    assert w.source_url == f"{BASE}/details/{ID}"
    assert w.description and w.description.startswith("A free Arabic book")


def test_creator_list_and_html_description_and_english_ltr():
    m = meta()
    m["metadata"].update(
        creator=["A One", "B Two"], language=["eng"], description="<p>Hello <b>world</b></p><p>second</p>"
    )
    a, _ = with_meta(m)
    w = a.get_work(ID)
    assert w.creator == "A One, B Two"
    assert w.description == "Hello world second"
    assert w.reading_direction == "ltr" and w.languages == ("en",)


def refused(m: dict[str, Any]) -> None:
    a, _ = with_meta(m)
    with pytest.raises(SourceError) as e:
        a.get_work(ID)
    assert e.value.code == "not_found"
    with pytest.raises(SourceError) as e:
        a.list_units(ID, "ar")
    assert e.value.code == "not_found"


def test_get_work_refuses_item_without_open_licence():
    m = meta()
    del m["metadata"]["licenseurl"]
    refused(m)
    m2 = meta()
    m2["metadata"]["licenseurl"] = "https://example.com/all-rights-reserved"
    refused(m2)


def test_get_work_refuses_excluded_collection_even_with_licence():
    m = meta()
    m["metadata"]["collection"] = ["booksbylanguage_arabic", "inlibrary"]
    refused(m)
    m2 = meta()
    m2["metadata"]["collection"] = "printdisabled"
    refused(m2)


def test_get_work_refuses_access_restricted_item():
    m = meta()
    m["metadata"]["access-restricted-item"] = "true"
    refused(m)


def test_pasted_url_cannot_bypass_the_licence_filter():
    m = meta()
    del m["metadata"]["licenseurl"]
    a, _ = with_meta(m)
    key = a.resolve_url(f"{BASE}/details/{ID}")
    assert key == ID
    with pytest.raises(SourceError) as e:
        a.get_work(key)
    assert e.value.code == "not_found"


def test_empty_metadata_is_not_found():
    a, _ = with_meta({})
    with pytest.raises(SourceError) as e:
        a.get_work(ID)
    assert e.value.code == "not_found"


@pytest.mark.parametrize("bad", ["", "../x", "a/b", "a b", "-x", "x" * 101, "a?b=1"])
def test_bad_keys_not_found_without_request(bad):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.get_work(bad)
    assert e.value.code == "not_found"
    assert http.calls == []


def test_resolve_url():
    a, _ = make()
    assert a.resolve_url(f"{BASE}/details/{ID}") == ID
    assert a.resolve_url(f"{BASE}/details/{ID}/page/3?q=x#y") == ID
    assert a.resolve_url(f"https://www.archive.org/details/{ID}") == ID
    for bad in (
        f"http://archive.org/details/{ID}",
        f"https://evil.example/details/{ID}",
        f"{BASE}/download/{ID}/x.pdf",
        f"{BASE}/details/",
        f"{BASE}:8443/details/{ID}",
        "not a url",
    ):
        assert a.resolve_url(bad) is None


def test_list_units_available_picks_original_text_pdf():
    a, _ = with_meta(meta())
    (u,) = a.list_units(ID, "ar").units
    assert (u.source_key, u.unit_type, u.availability) == (ID, "one_shot", "available")
    assert a.book_file(ID) == FileRef(PDF_URL, "pdf")


def test_pdf_choice_prefers_original_over_derivative_and_text_over_image():
    m = meta()
    m["files"] = [
        {"name": "b_derived.pdf", "format": "Image Container PDF", "source": "derivative", "size": "5"},
        {"name": "a image.pdf", "format": "Image Container PDF", "source": "original", "size": "5"},
        {"name": "c text.pdf", "format": "Text PDF", "source": "derivative", "size": "5"},
    ]
    a, _ = with_meta(m)
    assert a.book_file(ID).url.endswith("/a%20image.pdf")
    m["files"].append({"name": "z.PDF", "format": "Text PDF", "source": "original", "size": "5"})
    a, _ = with_meta(m)
    assert a.book_file(ID).url.endswith("/z.PDF")


def test_file_name_quoting_arabic_space_and_specials():
    m = meta()
    m["files"] = [{"name": "dir/ملف #1 (a).pdf", "format": "Text PDF", "source": "original"}]
    a, _ = with_meta(m)
    assert a.book_file(ID).url == f"{BASE}/download/{ID}/{quote('dir/ملف #1 (a).pdf')}"
    assert "#" not in a.book_file(ID).url and " " not in a.book_file(ID).url


def test_unit_external_when_no_pdf():
    m = meta()
    m["files"] = [{"name": "x.epub", "format": "EPUB", "source": "original"}]
    a, _ = with_meta(m)
    (u,) = a.list_units(ID, "ar").units
    assert u.availability == "external" and u.external_url == f"{BASE}/details/{ID}"
    with pytest.raises(SourceError) as e:
        a.book_file(ID)
    assert e.value.code == "capability"


def pdf_bytes() -> bytes:
    return b"%PDF-1.4\n" + b"0" * 64


def test_fetch_book_downloads_on_download_class(tmp_path):
    data = pdf_bytes()
    a, http = make({("GET", PDF_URL): FakeResponse(body=data, media_type="application/pdf")})
    dest = tmp_path / "b.pdf"
    n = a.fetch_book(
        FileRef(PDF_URL, "pdf"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.VIEW)
    )
    assert n == len(data) and dest.read_bytes() == data
    assert http.calls[0].host_classes == ("download",)


def test_fetch_book_refuses_non_pdf_body(tmp_path):
    a, _ = make({("GET", PDF_URL): FakeResponse(body=b"<html>login</html>", media_type="text/html")})
    dest = tmp_path / "b.pdf"
    with pytest.raises(SourceError) as e:
        a.fetch_book(
            FileRef(PDF_URL, "pdf"), dest, max_bytes=defaults.BOOK_MAX_BYTES, ticket=Ticket(Priority.VIEW)
        )
    assert e.value.code == "unavailable" and not dest.exists()


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/download/x/y.pdf",
        f"http://archive.org/download/{ID}/a.pdf",
        f"{BASE}/details/{ID}",
        f"{BASE}/download/{ID}/../../control/x.pdf",
        f"{BASE}/download/{ID}",
        f"{BASE}/control/download/{ID}/a.pdf",
        "https://ia800407.us.archive.org/22/items/x/a.pdf",
    ],
)
def test_fetch_book_refuses_wrong_host_or_path(tmp_path, url):
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(url, "pdf"), tmp_path / "x", max_bytes=10, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "forbidden_host"
    assert http.calls == []


def test_fetch_book_refuses_epub_ref(tmp_path):
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(PDF_URL, "epub"), tmp_path / "x", max_bytes=10, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "capability"


def test_fetch_cover_on_covers_class_and_allowlist():
    url = f"{BASE}/services/img/{ID}"
    a, http = make({("GET", url): FakeResponse(body=b"\xff\xd8\xff", media_type="image/jpeg")})
    assert a.fetch_cover(url, ticket=Ticket(Priority.NEAR)).data == b"\xff\xd8\xff"
    assert http.calls[0].host_classes == ("covers",)
    for bad in ("https://evil.example/services/img/x", f"{BASE}/download/{ID}/a.jpg"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(bad, ticket=Ticket(Priority.NEAR))
        assert e.value.code == "forbidden_host"


def latest_url(page: int = 1) -> str:
    q = TAIL.removeprefix(" AND ") + " AND language:(ara) AND -title:(btv1b*)"
    return (
        f"{BASE}/advancedsearch.php?q={quote(q, safe='')}{FL}&sort[]=publicdate%20desc"
        f"&rows={defaults.LATEST_ROW_LIMIT}&page={page}&output=json"
    )


def test_latest_is_a_capability():
    assert ArchiveAdapter().info.capabilities == {"search", "work", "catalog", "book_file", "latest"}


def test_latest_is_the_filtered_search_newest_first():
    a, http = make({("GET", latest_url()): FakeResponse(path=FIX / "latest.json")})
    res = a.latest(1)
    [call] = http.calls
    assert call.url == latest_url() and call.host_classes == ("api",)
    assert call.priority == Priority.INTERACTIVE
    assert [i.source_key for i in res.items] == ["alayyam-taha-hussein", "open-physics-notes-2026"]
    first = res.items[0]
    assert first.title == "الأيام" and first.creator == "طه حسين" and first.languages == ("ar",)
    assert first.description == "كتاب في الأدب العربي"
    assert first.cover_url == f"{BASE}/services/img/alayyam-taha-hussein"
    assert res.next_page == 2  # numFound 36476 > 20


def test_latest_forwards_the_ticket():
    a, http = make({("GET", latest_url(3)): FakeResponse(path=FIX / "latest.json")})
    a.latest(3, ticket=Ticket(Priority.BACKGROUND))
    assert http.calls[0].priority == Priority.BACKGROUND


def test_latest_page_bounds():
    last = defaults.LATEST_MAX_PAGE
    a, http = make({("GET", latest_url(last)): FakeResponse(path=FIX / "latest.json")})
    assert a.latest(last).next_page is None  # more results, but the latest list stops here
    assert a.latest(0) == a.latest(last + 1) == SearchResult((), None)
    assert len(http.calls) == 1


def test_latest_unexpected_answer_is_a_parse_error():
    a, _ = make({("GET", latest_url()): FakeResponse.json({"error": "x"})})
    with pytest.raises(SourceError) as e:
        a.latest(1)
    assert e.value.code == "parse_error"


def test_pages_are_capability_errors():
    a, _ = make()
    t = Ticket(Priority.VIEW)
    with pytest.raises(SourceError) as e:
        a.page_descriptor(ID, ticket=t)
    assert e.value.code == "capability"


def test_transport_failure_marks_down():
    now = [0.0]
    a = ArchiveAdapter()
    a._clock = lambda: now[0]  # type: ignore[attr-defined]
    http = FakeSourceHttp({}, classes=a.host_classes)
    a.bind_http(http)
    url = f"{BASE}/metadata/{ID}"
    http.fail(url, "connect")
    with pytest.raises(SourceError):
        a.get_work(ID)
    assert a.status()[0] == "unavailable"
    n = len(http.calls)
    with pytest.raises(SourceError):
        a.get_work(ID)
    assert len(http.calls) == n


def _jpeg(w: int, h: int) -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(out, format="JPEG")
    return out.getvalue()


def test_the_archive_logo_placeholder_is_no_cover():
    # live 2026-12-23: items without a thumbnail answer /services/img/ with the Archive logo (320x220, ~3.7 KB)
    url = f"{BASE}/services/img/{ID}"
    logo = _jpeg(*defaults.ARCHIVE_PLACEHOLDER_SIZE)
    assert len(logo) <= defaults.ARCHIVE_PLACEHOLDER_MAX_BYTES
    a, _ = make({("GET", url): FakeResponse(body=logo, media_type="image/jpeg")})
    with pytest.raises(SourceError) as e:
        a.fetch_cover(url, ticket=Ticket(Priority.NEAR))
    assert e.value.code == "not_found"


def test_a_real_thumbnail_is_kept():
    url = f"{BASE}/services/img/{ID}"
    real = _jpeg(180, 256)
    a, _ = make({("GET", url): FakeResponse(body=real, media_type="image/jpeg")})
    assert a.fetch_cover(url, ticket=Ticket(Priority.NEAR)).data == real


def test_latest_is_arabic_first():
    # owner 2026-12-23: Arabic first; the mixed list was all English (1902 newspapers)
    assert defaults.ARCHIVE_LATEST_LANGUAGES == ("ara",)


def _doc(ident: str, title: str) -> dict[str, object]:
    return {"identifier": ident, "title": title, "language": "ara", "licenseurl": ""}


def test_a_title_that_is_only_an_id_is_left_out():
    # live 2026-12-23: 17 of 20 newest Arabic items were scanned manuscripts titled "btv1b110007497"
    docs = [
        _doc("btv1b110007497", "btv1b110007497"),
        _doc("ark-gallica-1", "btv1b11001234x"),
        _doc("some-item", "SOME-ITEM"),
        _doc("alayyam", "الأيام"),
        _doc("arabic-1902", "Al-Ahram 1902"),
        _doc("x1", "1001"),
    ]
    a, _ = make({("GET", latest_url()): FakeResponse.json({"response": {"numFound": 6, "docs": docs}})})
    assert [i.source_key for i in a.latest(1).items] == ["alayyam", "arabic-1902", "x1"]


def test_latest_skips_untitled_manuscript_scans_in_the_query():
    # live 2026-12-23: after dropping id-titled items, page 1 of the latest list had only 3 of 20 left
    assert defaults.ARCHIVE_LATEST_EXCLUDE_TITLES == ("btv1b*",)
