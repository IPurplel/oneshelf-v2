"""Diesel Sweeties: strips as page images in volumes of 100; only the 2000-2008 strips (CC BY-NC 2.5)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.dieselsweeties import DieselSweetiesAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "dieselsweeties"
BASE = "https://www.dieselsweeties.com"
IMG1 = f"{BASE}/hstrips/0/0/0/0/00001.png"
IMG2181 = f"{BASE}/hstrips/0/2/1/8/02181.png"
PNG = b"\x89PNG-strip"

ROUTES = {
    ("GET", f"{BASE}/archive/1"): FakeResponse.from_file(FIX / "archive_1.html"),
    ("GET", f"{BASE}/archive/2181"): FakeResponse.from_file(FIX / "archive_2181.html"),
    ("GET", IMG1): FakeResponse(body=PNG, media_type="image/png"),
    ("GET", IMG2181): FakeResponse(body=PNG, media_type="image/png"),
}


def make(routes=None) -> tuple[DieselSweetiesAdapter, FakeSourceHttp]:
    a = DieselSweetiesAdapter()
    http = FakeSourceHttp(ROUTES if routes is None else routes, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info_and_host_classes():
    a = DieselSweetiesAdapter()
    assert a.info.id == "dieselsweeties" and a.info.kinds == ("comic",) and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert a.info.attribution == "Diesel Sweeties by Richard Stevens 3 — CC BY-NC 2.5"
    assert {c.name: c.hosts for c in a.host_classes} == {"site": ("www.dieselsweeties.com",)}


def test_unbound_is_unavailable_and_configure_rejects_settings():
    a = DieselSweetiesAdapter()
    assert a.status()[0] == "unavailable"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_work_latest_and_units_need_no_request():
    a, http = make({})
    w = a.get_work("dieselsweeties")
    assert (w.title, w.creator, w.content_type, w.reading_direction) == (
        "Diesel Sweeties",
        "Richard Stevens 3",
        "comic",
        "ltr",
    )
    assert w.cover_url == defaults.DIESELSWEETIES_COVER_URL == IMG1
    assert [x.source_key for x in a.latest(1).items] == ["dieselsweeties"] and a.latest(2).items == ()
    res = a.list_units("dieselsweeties", "en")
    assert res.complete and len(res.units) == 22
    assert (res.units[0].source_key, res.units[0].title, res.units[0].page_count) == ("v1", "#1–#100", 100)
    last = res.units[-1]
    assert (last.source_key, last.title, last.page_count) == ("v22", "#2101–#2181", 81)
    assert a.list_units("dieselsweeties", "de").units == ()
    assert not http.calls
    with pytest.raises(SourceError) as e:
        a.get_work("other")
    assert e.value.code == "not_found"


def test_nothing_after_2008_is_offered():
    a, http = make()
    items = [
        item
        for unit in a.list_units("dieselsweeties", "en").units
        for item in a.page_descriptor(unit.source_key, ticket=view()).items
    ]
    assert items == [str(n) for n in range(1, 2182)] and not http.calls
    for bad in ("v23", "v0", "v01", "1", "y2008"):
        with pytest.raises(SourceError) as e:
            a.page_descriptor(bad, ticket=view())
        assert e.value.code == "not_found"
    forged = PageDescriptor("v22", "v", "orig", ("2182",), "2026-12-24T00:00:00.000Z")
    with pytest.raises(SourceError) as e:
        a.fetch_page("v22", forged, 0, ticket=view())
    assert e.value.code == "not_found" and not http.calls


def test_page_reads_the_strip_page_then_the_image_unaltered():
    a, http = make()
    desc = a.page_descriptor("v22", ticket=view())
    img = a.fetch_page("v22", desc, len(desc.items) - 1, ticket=view())
    assert (img.data, img.media_type) == (PNG, "image/png")
    calls = len(http.calls)
    assert calls == 2
    a.fetch_page("v22", desc, len(desc.items) - 1, ticket=view())
    assert len(http.calls) == calls + 1  # the image address is remembered
    first = a.page_descriptor("v1", ticket=view())
    assert a.fetch_page("v1", first, 0, ticket=view()).data == PNG


def test_page_outside_the_unit_is_refused():
    a, http = make()
    desc = a.page_descriptor("v1", ticket=view())
    with pytest.raises(SourceError) as e:
        a.fetch_page("v1", desc, 100, ticket=view())
    assert e.value.code == "not_found"
    for item in ("101", "01", "-1", "x", "../1"):
        forged = PageDescriptor("v1", "v", "orig", (item,), desc.fetched_at)
        with pytest.raises(SourceError) as e:
            a.fetch_page("v1", forged, 0, ticket=view())
        assert e.value.code == "not_found"
    assert not http.calls


@pytest.mark.parametrize(
    "src",
    [
        "https://evil.example/hstrips/0/0/0/0/00001.png",
        "/hstrips/0/0/0/0/00002.png",  # another strip
        "/imgville/ad.png",
    ],
)
def test_page_without_its_own_strip_image_is_unavailable(src):
    html = f'<img src="{src}">'.encode()
    a, http = make({("GET", f"{BASE}/archive/1"): FakeResponse(body=html, media_type="text/html")})
    desc = a.page_descriptor("v1", ticket=view())
    with pytest.raises(SourceError) as e:
        a.fetch_page("v1", desc, 0, ticket=view())
    assert e.value.code == "unavailable" and len(http.calls) == 1


def test_search_matches_the_comic_and_its_author():
    a, http = make()
    assert a.search("diesel sweeties", 1, languages=("en",)).items
    assert a.search("Richard Stevens", 1, languages=("ar", "en")).items
    assert not a.search("zzzz", 1, languages=("en",)).items
    assert not a.search("", 1, languages=("en",)).items
    assert not a.search("diesel", 2, languages=("en",)).items
    assert not a.search("diesel", 1, languages=("de",)).items
    assert not http.calls


def test_resolve_url():
    a = DieselSweetiesAdapter()
    for url in (
        f"{BASE}/",
        f"{BASE}/comics/",
        f"{BASE}/archive/2181",
        "https://dieselsweeties.com/archive/1",
    ):
        assert a.resolve_url(url) == "dieselsweeties"
    for url in (
        f"{BASE}/archive/2182",  # 2009: not offered
        f"{BASE}/ics/1/",
        "http://www.dieselsweeties.com/",
        "https://store.dieselsweeties.com/",
        "https://x.example/",
    ):
        assert a.resolve_url(url) is None, url


def test_cover_shows_the_whole_strip_and_only_strips():
    buf = io.BytesIO()
    Image.new("L", (600, 200), 255).save(buf, format="PNG")
    a, _ = make({("GET", IMG1): FakeResponse(body=buf.getvalue(), media_type="image/png")})
    cover = a.fetch_cover(IMG1, ticket=view())
    assert Image.open(io.BytesIO(cover.data)).size == (600, 900)
    for url in (f"{BASE}/imgville/heartlogo.png", f"{BASE}/hstrips/0/2/1/8/02182.png"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(url, ticket=view())
        assert e.value.code == "forbidden_host"


def test_no_book_files(tmp_path):
    a = DieselSweetiesAdapter()
    for call in (
        lambda: a.book_file("v1"),
        lambda: a.fetch_book(None, tmp_path / "x", max_bytes=1, ticket=view()),  # type: ignore[arg-type]
    ):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"
