"""Sandra and Woo: strips as page images, one unit per year; only the comic strips (CC BY-NC-ND 3.0)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.sandraandwoo import SandraAndWooAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).parents[2] / "fixtures" / "sources" / "sandraandwoo"
BASE = "https://www.sandraandwoo.com"
ARCHIVE = f"{BASE}/archive/"
P1 = "2008/10/19/a-sly-raccoon"
P20 = "2008/12/29/0020-failures-of-mankind"
IMG1 = f"{BASE}/comics/2008-10-19-a-sly-raccoon.png"
IMG20 = f"{BASE}/comics/2008-12-29-%5B0020%5D-failures-of-mankind.png"
PNG = b"\x89PNG-strip"

ROUTES = {
    ("GET", ARCHIVE): FakeResponse.from_file(FIX / "archive.html"),
    ("GET", f"{BASE}/{P1}/"): FakeResponse.from_file(FIX / "post_0001.html"),
    ("GET", f"{BASE}/{P20}/"): FakeResponse.from_file(FIX / "post_0020.html"),
    ("GET", IMG1): FakeResponse(body=PNG, media_type="image/png"),
    ("GET", IMG20): FakeResponse(body=PNG, media_type="image/png"),
}


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def make(routes=None, clock=None) -> tuple[SandraAndWooAdapter, FakeSourceHttp]:
    a = SandraAndWooAdapter(clock=clock or Clock())
    http = FakeSourceHttp(ROUTES if routes is None else routes, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info_and_host_classes():
    a = SandraAndWooAdapter()
    assert a.info.id == "sandraandwoo" and a.info.kinds == ("comic",) and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert a.info.attribution == "Sandra and Woo by Oliver Knörzer & Puri Andini — CC BY-NC-ND 3.0"
    assert {c.name: c.hosts for c in a.host_classes} == {"site": ("www.sandraandwoo.com",)}


def test_unbound_is_unavailable_and_configure_rejects_settings():
    a = SandraAndWooAdapter()
    assert a.status()[0] == "unavailable"
    with pytest.raises(SourceError) as e:
        a.list_units("sandraandwoo", "en")
    assert e.value.code == "unavailable"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_work_and_latest_need_no_request():
    a, http = make({})
    w = a.get_work("sandraandwoo")
    assert (w.title, w.creator, w.content_type, w.reading_direction) == (
        "Sandra and Woo",
        "Oliver Knörzer & Puri Andini",
        "comic",
        "ltr",
    )
    assert w.cover_url == defaults.SANDRAANDWOO_COVER_URL and w.source_url == ARCHIVE
    assert [x.source_key for x in a.latest(1).items] == ["sandraandwoo"]
    assert a.latest(2).items == () and not http.calls
    with pytest.raises(SourceError) as e:
        a.get_work("other")
    assert e.value.code == "not_found"


def test_units_are_years_of_numbered_strips_only():
    a, http = make()
    res = a.list_units("sandraandwoo", "en")
    assert res.complete
    assert [u.source_key for u in res.units] == [
        "y2008",
        "y2009",
        "y2010",
        "y2013",
        "y2014",
        "y2018",
        "y2020",
        "y2023",
    ]
    first = res.units[0]
    assert (first.title, first.number, first.page_count) == ("2008", "2008", 3)
    assert first.published_at == "2008-12-29T00:00:00.000Z" and first.availability == "available"
    # oldest first; "Welcome", news, artwork and fan art are not comic strips of this licence
    assert a.page_descriptor("y2008", ticket=view()).items == (
        P1,
        "2008/10/27/homesickness",
        P20,
    )
    items = [p for u in res.units for p in a.page_descriptor(u.source_key, ticket=view()).items]
    assert not [p for p in items if "artwork" in p or "fanart" in p or "welcome" in p or "scarlet" in p]
    assert "2018/09/24/1024-not-a-gentlecoon" in items and "2020/06/10/1185-nightmares" in items
    assert len(http.calls) == 1


def test_index_is_reused_until_its_ttl():
    clock = Clock()
    a, http = make(clock=clock)
    a.list_units("sandraandwoo", "en")
    a.list_units("sandraandwoo", "en")
    assert len(http.calls) == 1
    clock.now = defaults.SANDRAANDWOO_INDEX_TTL_S + 1
    a.list_units("sandraandwoo", "en")
    assert len(http.calls) == 2


def test_other_language_and_bad_units():
    a, http = make()
    assert a.list_units("sandraandwoo", "de").units == () and not http.calls
    for bad in ("2008", "y1999", "y20080", "v1"):
        with pytest.raises(SourceError) as e:
            a.page_descriptor(bad, ticket=view())
        assert e.value.code == "not_found"


def test_empty_archive_is_a_parse_error():
    a, _ = make({("GET", ARCHIVE): FakeResponse(body=b"<html></html>", media_type="text/html")})
    with pytest.raises(SourceError) as e:
        a.list_units("sandraandwoo", "en")
    assert e.value.code == "parse_error"


def test_page_reads_the_post_then_the_image_unaltered():
    a, http = make()
    desc = a.page_descriptor("y2008", ticket=view())
    assert desc.items[0] == P1 and desc.items[-1] == P20 and desc.quality == "orig"
    img = a.fetch_page("y2008", desc, 0, ticket=view())
    assert (img.data, img.media_type) == (PNG, "image/png")
    a.fetch_page("y2008", desc, len(desc.items) - 1, ticket=view())  # brackets in the file name
    calls = len(http.calls)
    a.fetch_page("y2008", desc, 0, ticket=view())
    assert len(http.calls) == calls + 1  # the image address is remembered


def test_page_outside_the_unit_is_refused():
    a, http = make()
    desc = a.page_descriptor("y2008", ticket=view())
    with pytest.raises(SourceError) as e:
        a.fetch_page("y2008", desc, len(desc.items), ticket=view())
    assert e.value.code == "not_found"
    for item in ("2010/02/05/0142-a-payback-time", "2008/10/19/../../x", "https://evil.example/a"):
        forged = PageDescriptor("y2008", "v", "orig", (item,), desc.fetched_at)
        with pytest.raises(SourceError) as e:
            a.fetch_page("y2008", forged, 0, ticket=view())
        assert e.value.code == "not_found"


def test_post_without_a_comic_image_is_unavailable():
    routes = dict(ROUTES)
    routes[("GET", f"{BASE}/{P1}/")] = FakeResponse(
        body=b'<div id="comic"><img src="https://evil.example/comics/a.png"></div>', media_type="text/html"
    )
    a, _ = make(routes)
    desc = a.page_descriptor("y2008", ticket=view())
    with pytest.raises(SourceError) as e:
        a.fetch_page("y2008", desc, 0, ticket=view())
    assert e.value.code == "unavailable"


def test_search_matches_the_comic_its_authors_and_strips():
    a, http = make()
    assert [x.source_key for x in a.search("sandra and woo", 1, languages=("en",)).items]
    assert a.search("Puri Andini", 1, languages=("en",)).items and not http.calls
    assert a.search("payback time", 1, languages=("ar", "en")).items
    assert not a.search("zzzz", 1, languages=("en",)).items
    assert not a.search("sandra", 2, languages=("en",)).items
    assert not a.search("sandra", 1, languages=("de",)).items


def test_resolve_url():
    a = SandraAndWooAdapter()
    for url in (f"{BASE}/", ARCHIVE, f"{BASE}/{P20}/"):
        assert a.resolve_url(url) == "sandraandwoo"
    for url in (f"{BASE}/gaia/", f"{BASE}/woode/", "http://www.sandraandwoo.com/", "https://x.example/"):
        assert a.resolve_url(url) is None


def test_cover_shows_the_whole_strip_and_only_comics():
    buf = io.BytesIO()
    Image.new("L", (980, 331), 255).save(buf, format="PNG")
    url = defaults.SANDRAANDWOO_COVER_URL
    a, _ = make({("GET", url): FakeResponse(body=buf.getvalue(), media_type="image/png")})
    cover = a.fetch_cover(url, ticket=view())
    assert Image.open(io.BytesIO(cover.data)).size == (980, 1470)
    with pytest.raises(SourceError) as e:
        a.fetch_cover(f"{BASE}/images/design/f-icon.png", ticket=view())
    assert e.value.code == "forbidden_host"


def test_no_book_files(tmp_path):
    a = SandraAndWooAdapter()
    for call in (
        lambda: a.book_file("y2008"),
        lambda: a.fetch_book(None, tmp_path / "x", max_bytes=1, ticket=view()),  # type: ignore[arg-type]
    ):
        with pytest.raises(SourceError) as e:
            call()
        assert e.value.code == "capability"
