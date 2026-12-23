from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from protego import Protego

from oneshelf.settings import defaults
from oneshelf.sources.base import FileRef, Priority, SourceError, Ticket
from oneshelf.sources.governor import check_caps
from oneshelf.sources.openstax import CATALOG_URL, OpenStaxAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "openstax"
MEDIA = "https://assets.openstax.org/oscms-prodcms/media/documents"
PDF = f"{MEDIA}/calculus-volume-1_-_WEB.pdf"
KEY = "calculus-volume-1"
CATALOG = json.loads((FIX / "books.json").read_text(encoding="utf-8"))


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(catalog: Any = None, *, clock: Clock | None = None) -> tuple[OpenStaxAdapter, FakeSourceHttp]:
    a = OpenStaxAdapter(clock=clock or Clock())
    routes = {
        ("GET", CATALOG_URL): FakeResponse.json(CATALOG if catalog is None else catalog),
        ("GET", PDF): FakeResponse.from_file(FIX / "tiny.pdf", media_type="application/pdf"),
    }
    http = FakeSourceHttp(routes, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def with_book(**changes: Any) -> dict[str, Any]:
    book = json.loads(json.dumps(next(b for b in CATALOG["items"] if b["meta"]["slug"] == KEY)))
    book.update(changes)
    return {"meta": {"total_count": 1}, "items": [book]}


def test_info_and_host_classes() -> None:
    a = OpenStaxAdapter()
    assert a.info.id == "openstax" and a.info.book_format == "pdf" and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "book_file", "latest"}
    assert {c.name for c in a.host_classes} == {"site", "files"}
    check_caps("openstax", a.host_classes)


def test_robots_allows_the_catalogue_path() -> None:
    rules = Protego.parse((FIX / "robots-openstax.txt").read_text(encoding="utf-8"))
    assert rules.can_fetch(CATALOG_URL, "OneShelf")
    assert not rules.can_fetch("https://openstax.org/apps/cms/api/spike", "OneShelf")


def test_status_ok_when_bound_unavailable_when_not() -> None:
    assert OpenStaxAdapter().status()[0] == "unavailable"
    a, _ = make()
    assert a.status() == ("ok", None)


def test_search_lists_only_live_cc_english_books() -> None:
    a, http = make()
    res = a.search("e", 1, languages=["en"])
    titles = {i.title for i in res.items}
    assert titles == {
        "Additive Manufacturing Essentials",
        "Calculus Volume 1",
        "Introduction to Intellectual Property",
        "Biology 2e",
    }
    assert res.next_page is None
    assert http.calls[0].priority == Priority.INTERACTIVE
    assert http.calls[0].host_classes == ("site",)


def test_search_by_title_and_subject_shows_licence() -> None:
    a, _ = make()
    (hit,) = a.search("CALCULUS volume", 1, languages=["en"]).items
    assert hit.source_key == KEY
    assert hit.content_type == "book" and hit.languages == ("en",) and hit.cover_url is None
    assert hit.source_url == f"https://openstax.org/details/books/{KEY}"
    assert hit.creator == "Gilbert Strang"
    assert hit.description is not None and hit.description.startswith("CC BY-NC-SA 4.0")
    assert [i.title for i in a.search("math", 1, languages=["en"]).items] == ["Calculus Volume 1"]
    by = a.search("intellectual property", 1, languages=["en"]).items[0]
    assert by.description is not None and by.description.startswith("CC BY 4.0")


def test_search_blank_query_or_bad_page_sends_nothing() -> None:
    a, http = make()
    assert a.search("  ", 1, languages=["en"]).items == ()
    assert a.search("math", 0, languages=["en"]).items == ()
    assert http.calls == []


def test_search_pages() -> None:
    base = with_book()["items"][0]
    books = [
        {**base, "title": f"Calculus {n:02d}", "meta": {**base["meta"], "slug": f"c-{n}"}} for n in range(25)
    ]
    a, _ = make({"meta": {"total_count": 25}, "items": books})
    first = a.search("calculus", 1, languages=["en"])
    assert len(first.items) == 20 and first.next_page == 2
    second = a.search("calculus", 2, languages=["en"])
    assert len(second.items) == 5 and second.next_page is None


def test_catalogue_is_cached_until_the_ttl() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    a.search("math", 1, languages=["en"])
    a.get_work(KEY)
    a.book_file(KEY)
    assert [c.url for c in http.calls] == [CATALOG_URL]
    clock.now += defaults.OPENSTAX_CATALOG_TTL_S + 1
    a.get_work(KEY)
    assert [c.url for c in http.calls] == [CATALOG_URL, CATALOG_URL]


def test_catalogue_follows_offsets_until_total_count() -> None:
    a, http = make()
    http.add("GET", CATALOG_URL, FakeResponse.json({**with_book(), "meta": {"total_count": 2}}))
    more = with_book(title="Second Book")
    more["items"][0]["meta"]["slug"] = "second-book"
    http.add("GET", f"{CATALOG_URL}&offset=1", FakeResponse.json(more))
    assert a.get_work("second-book").title == "Second Book"
    assert a.get_work(KEY).title == "Calculus Volume 1"


@pytest.mark.parametrize("bad", [[], {"items": "x"}, {"meta": {}}])
def test_malformed_catalogue_is_parse_error(bad: Any) -> None:
    a, _ = make(bad)
    with pytest.raises(SourceError) as e:
        a.search("math", 1, languages=["en"])
    assert e.value.code == "parse_error"


@pytest.mark.parametrize(
    "changes",
    [
        {"book_state": "retired"},
        {"license_url": None},
        {"license_url": "https://example.com/licenses/by/4.0/"},
        {"pdf_url": None, "high_resolution_pdf_url": None},
        {
            "pdf_url": "https://evil.example/oscms-prodcms/media/documents/a.pdf",
            "high_resolution_pdf_url": None,
        },
        {"pdf_url": f"{MEDIA}/..%2f..%2fa.pdf", "high_resolution_pdf_url": None},
        {"pdf_url": f"{MEDIA}/a.pdf?x=1", "high_resolution_pdf_url": None},
        {"title": ""},
    ],
)
def test_unlistable_books_are_left_out(changes: dict[str, Any]) -> None:
    a, _ = make(with_book(**changes))
    with pytest.raises(SourceError) as e:
        a.get_work(KEY)
    assert e.value.code == "not_found"


def test_high_resolution_pdf_is_the_fallback() -> None:
    a, _ = make(with_book(pdf_url=None))
    assert a.book_file(KEY).url == PDF


def test_resolve_url() -> None:
    a = OpenStaxAdapter()
    assert a.resolve_url(f"https://openstax.org/details/books/{KEY}") == KEY
    assert a.resolve_url(f"https://openstax.org/books/{KEY}/pages/1-introduction") == KEY
    assert a.resolve_url(f"https://evil.example/details/books/{KEY}") is None
    assert a.resolve_url("https://openstax.org/subjects") is None
    assert a.resolve_url("calculus") is None


def test_work_and_single_unit() -> None:
    a, _ = make()
    w = a.get_work(KEY)
    assert w.title == "Calculus Volume 1" and w.reading_direction == "ltr"
    res = a.list_units(KEY, "en")
    (u,) = res.units
    assert res.complete and u.source_key == KEY and u.unit_type == "one_shot"
    assert u.availability == "available"


def test_bad_key_is_not_found_without_request() -> None:
    a, http = make()
    for fn in (a.get_work, a.book_file):
        with pytest.raises(SourceError) as e:
            fn("../x")
        assert e.value.code == "not_found"
    assert http.calls == []


def test_fetch_book_downloads_the_pdf_from_the_files_class(tmp_path: Path) -> None:
    a, http = make()
    dest = tmp_path / "b.pdf"
    ref = a.book_file(KEY)
    assert ref == FileRef(url=PDF, format="pdf")
    size = a.fetch_book(ref, dest, max_bytes=10**9, ticket=Ticket(Priority.VIEW))
    assert size == dest.stat().st_size and dest.read_bytes().startswith(b"%PDF-")
    assert http.calls[-1].host_classes == ("files",)


def test_fetch_book_rejects_non_pdf_and_too_large(tmp_path: Path) -> None:
    a, http = make()
    dest = tmp_path / "b.pdf"
    http.add("GET", PDF, FakeResponse(body=b"<html>no</html>", media_type="text/html"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file(KEY), dest, max_bytes=10**9, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "unavailable" and not dest.exists()
    http.add("GET", PDF, FakeResponse.from_file(FIX / "tiny.pdf", media_type="application/pdf"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(a.book_file(KEY), dest, max_bytes=4, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "too_large" and not dest.exists()


@pytest.mark.parametrize(
    "url",
    [
        "http://assets.openstax.org/oscms-prodcms/media/documents/a.pdf",
        "https://evil.example/oscms-prodcms/media/documents/a.pdf",
        "https://assets.openstax.org:8443/oscms-prodcms/media/documents/a.pdf",
        "https://assets.openstax.org/other/a.pdf",
    ],
)
def test_fetch_book_refuses_other_links(url: str, tmp_path: Path) -> None:
    a, http = make()
    with pytest.raises(SourceError) as e:
        a.fetch_book(FileRef(url, "pdf"), tmp_path / "x", max_bytes=10, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "forbidden_host" and http.calls == []


def test_transport_failure_marks_the_source_down_then_retries() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    http.fail(CATALOG_URL, "connect")
    for _ in range(2):
        with pytest.raises(SourceError):
            a.search("math", 1, languages=["en"])
    assert len(http.calls) == 1 and a.status()[0] == "unavailable"


def test_unsupported_capabilities() -> None:
    a, _ = make()
    t = Ticket(Priority.VIEW)
    for fn in (lambda: a.page_descriptor(KEY, ticket=t),):
        with pytest.raises(SourceError) as e:
            fn()
        assert e.value.code == "capability"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_a_preempted_download_keeps_the_partial_file(tmp_path: Path) -> None:
    a, http = make()
    ref = a.book_file(KEY)
    dest = tmp_path / "b.pdf"
    dest.write_bytes(b"%PDF-part")
    http.fail(PDF, SourceError("preempted"))
    with pytest.raises(SourceError) as e:
        a.fetch_book(ref, dest, max_bytes=10**9, ticket=Ticket(Priority.VIEW))
    assert e.value.code == "preempted" and dest.exists()


@pytest.mark.parametrize(
    "failure", ["connect", SourceError("rate_limited"), SourceError("unavailable")], ids=str
)
def test_a_failed_refresh_keeps_the_old_catalogue(failure: Any) -> None:
    clock = Clock()
    a, http = make(clock=clock)
    a.get_work(KEY)
    clock.now += defaults.OPENSTAX_CATALOG_TTL_S + 1
    http.fail(CATALOG_URL, failure)
    assert a.get_work(KEY).title == "Calculus Volume 1"
    assert a.search("calculus", 1, languages=["en"]).items
    calls = len(http.calls)
    assert a.book_file(KEY).url == PDF
    assert len(http.calls) == calls  # no new request for a while after the failure
    clock.now += 601
    a.get_work(KEY)
    assert len(http.calls) == calls + 1


def test_a_malformed_refresh_keeps_the_old_catalogue() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    a.get_work(KEY)
    clock.now += defaults.OPENSTAX_CATALOG_TTL_S + 1
    http.add("GET", CATALOG_URL, FakeResponse.json([]))
    assert a.get_work(KEY)


def test_an_empty_refresh_keeps_the_old_catalogue() -> None:
    clock = Clock()
    a, http = make(clock=clock)
    before = [i.source_key for i in a.search("e", 1, languages=["en"]).items]
    clock.now += defaults.OPENSTAX_CATALOG_TTL_S + 1
    http.add("GET", CATALOG_URL, FakeResponse.json({"meta": {"total_count": 0}, "items": []}))
    assert [i.source_key for i in a.search("e", 1, languages=["en"]).items] == before


def test_a_running_refresh_does_not_block_readers_of_the_old_copy() -> None:
    clock = Clock()
    a, _ = make(clock=clock)
    a.get_work(KEY)
    clock.now += defaults.OPENSTAX_CATALOG_TTL_S + 1
    got: list[str] = []
    with a._lock:  # another caller is refreshing
        t = threading.Thread(target=lambda: got.append(a.get_work(KEY).title), daemon=True)
        t.start()
        t.join(2)
        assert got == ["Calculus Volume 1"]


def test_latest_is_newest_published_first(monkeypatch: pytest.MonkeyPatch) -> None:
    a, http = make()
    res = a.latest(1)
    assert [i.source_key for i in res.items] == [
        "additive-manufacturing-essentials",
        "introduction-intellectual-property",
        "biology-2e",
        "calculus-volume-1",
    ]
    assert res.next_page is None and len(http.calls) == 1 and "publish_date" in http.calls[0].url
    monkeypatch.setattr(defaults, "LATEST_ROW_LIMIT", 3)
    assert a.latest(1).next_page == 2
    assert [i.source_key for i in a.latest(2).items] == ["calculus-volume-1"]


# ---- covers: SVG on the CMS, served as a PNG made on the server (owner ask 2026-12-23) ----------------------
SVG_URL = f"{MEDIA}/Calculus_V1_web_card.svg"
SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 300">'
    b'<rect width="200" height="300" fill="#2a6"/></svg>'
)


def test_listing_carries_the_cms_cover() -> None:
    a, _ = make(with_book(cover_url=SVG_URL))
    (hit,) = a.search("calculus", 1, languages=["en"]).items
    assert hit.cover_url == SVG_URL


@pytest.mark.parametrize(
    "cover",
    [None, "", "https://evil.example/a.svg", f"{MEDIA}/a.pdf", "https://openstax.org/media/a.svg", 7],
)
def test_a_cover_off_the_cms_media_path_is_dropped(cover: Any) -> None:
    a, _ = make(with_book(cover_url=cover))
    (hit,) = a.search("calculus", 1, languages=["en"]).items
    assert hit.cover_url is None


def test_fetch_cover_renders_the_svg_as_png_on_the_files_class() -> None:
    a, http = make()
    http.add("GET", SVG_URL, FakeResponse(body=SVG, media_type="image/svg+xml"))
    img = a.fetch_cover(SVG_URL, ticket=Ticket(Priority.NEAR))
    assert img.media_type == "image/png" and img.data[:4] == b"\x89PNG"
    assert http.calls[0].host_classes == ("files",)
    assert http.calls[0].priority == Priority.NEAR


def test_fetch_cover_refuses_other_urls_without_a_request() -> None:
    a, http = make()
    for url in ("https://evil.example/a.svg", PDF, f"{MEDIA}/../x.svg"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(url, ticket=Ticket(Priority.NEAR))
        assert e.value.code == "forbidden_host"
    assert http.calls == []


def test_an_unsafe_svg_gives_no_cover() -> None:
    a, http = make()
    bad = b'<svg xmlns="http://www.w3.org/2000/svg"><image href="/etc/passwd"/></svg>'
    http.add("GET", SVG_URL, FakeResponse(body=bad, media_type="image/svg+xml"))
    with pytest.raises(SourceError) as e:
        a.fetch_cover(SVG_URL, ticket=Ticket(Priority.NEAR))
    assert e.value.code == "unavailable"


def test_a_cover_under_original_images_is_kept() -> None:
    # live 2026-12-23: Biology for AP Courses 2e has its SVG card under /media/original_images/
    url = "https://assets.openstax.org/oscms-prodcms/media/original_images/biology_2e_for_AP_courses_web_card.svg"
    a, http = make(with_book(cover_url=url))
    (hit,) = a.search("calculus", 1, languages=["en"]).items
    assert hit.cover_url == url
    http.add("GET", url, FakeResponse(body=SVG, media_type="image/svg+xml"))
    assert a.fetch_cover(url, ticket=Ticket(Priority.NEAR)).media_type == "image/png"


def test_a_square_cover_is_padded_to_the_shelf_shape() -> None:
    # live 2026-12-23: OpenStax cards are square, and the shelf crops covers to 2:3, cutting titles
    import io

    from PIL import Image

    square = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#2a6"/></svg>'
    a, http = make()
    http.add("GET", SVG_URL, FakeResponse(body=square, media_type="image/svg+xml"))
    img = Image.open(io.BytesIO(a.fetch_cover(SVG_URL, ticket=Ticket(Priority.NEAR)).data)).convert("RGB")
    w, h = img.size
    assert (w, h) == (defaults.SVG_RASTER_WIDTH, defaults.SVG_RASTER_WIDTH * 3 // 2)
    assert img.getpixel((w // 2, h // 2)) == (0x22, 0xAA, 0x66)  # the card, whole, in the middle
    assert img.getpixel((w // 2, 2)) == (0x22, 0xAA, 0x66)  # padding in the card's own edge colour
