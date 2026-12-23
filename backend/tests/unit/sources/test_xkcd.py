from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.xkcd import XkcdAdapter
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "xkcd"
BASE = "https://xkcd.com"
ARCHIVE = f"{BASE}/archive/"
IMG1 = "https://imgs.xkcd.com/comics/barrel_cropped_(1).jpg"
ROUTES = {
    ("GET", ARCHIVE): FakeResponse.from_file(FIX / "archive.html", media_type="text/html"),
    ("GET", f"{BASE}/1/info.0.json"): FakeResponse.from_file(FIX / "1.json"),
    ("GET", f"{BASE}/1663/info.0.json"): FakeResponse.from_file(FIX / "1663.json"),
    ("GET", IMG1): FakeResponse(body=b"\xff\xd8x", media_type="image/jpeg"),
}


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def make(routes=None, clock=None) -> tuple[XkcdAdapter, FakeSourceHttp]:
    a = XkcdAdapter(clock=clock or Clock())
    http = FakeSourceHttp(ROUTES if routes is None else routes, classes=a.host_classes)
    a.bind_http(http)
    return a, http


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info_and_host_classes():
    a = XkcdAdapter()
    assert a.info.id == "xkcd" and a.info.kinds == ("comic",) and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}
    assert a.info.attribution == "xkcd by Randall Munroe — CC BY-NC 2.5"
    assert {c.name: c.hosts for c in a.host_classes} == {
        "api": ("xkcd.com",),
        "images": ("imgs.xkcd.com",),
    }


def test_unbound_is_unavailable_and_configure_rejects_settings():
    a = XkcdAdapter()
    assert a.status()[0] == "unavailable"
    with pytest.raises(SourceError) as e:
        a.list_units("xkcd", "en")
    assert e.value.code == "unavailable"
    with pytest.raises(ValueError):
        a.configure({"x": 1})


def test_get_work_needs_no_request():
    a, http = make({})
    w = a.get_work("xkcd")
    assert (w.title, w.creator, w.content_type, w.reading_direction) == (
        "xkcd",
        "Randall Munroe",
        "comic",
        "ltr",
    )
    assert w.languages == ("en",) and w.cover_url == defaults.XKCD_COVER_URL
    assert w.source_url == ARCHIVE and not http.calls
    with pytest.raises(SourceError) as e:
        a.get_work("other")
    assert e.value.code == "not_found"


def test_units_are_volumes_of_100_without_interactive_strips():
    a, http = make()
    res = a.list_units("xkcd", "en")
    assert res.complete
    assert [u.source_key for u in res.units] == ["v1", "v2", "v5", "v15", "v16", "v34"]
    first = res.units[0]
    assert first.title == "#1–#100" and first.number == "1" and first.page_count == 4
    assert first.published_at == "2006-05-10T00:00:00.000Z" and first.availability == "available"
    assert res.units[-1].title == "#3301–#3340" and res.units[-1].page_count == 2
    # v17 would hold only 1608 and 1663 (interactive): it is left out
    assert [c.host_classes for c in http.calls] == [("api",)]


def test_index_is_cached_until_ttl():
    clock = Clock()
    a, http = make(clock=clock)
    a.list_units("xkcd", "en")
    a.page_descriptor("v1", ticket=view())
    assert len(http.calls) == 1
    clock.now = defaults.XKCD_INDEX_TTL_S + 1
    a.list_units("xkcd", "en")
    assert len(http.calls) == 2


def test_page_descriptor_lists_strip_numbers_in_order_with_one_request():
    a, http = make()
    d = a.page_descriptor("v1", ticket=view())
    assert d.items == ("1", "2", "99", "100") and d.quality == "orig"
    assert PageDescriptor.from_json(d.to_json()) == d
    assert len(http.calls) == 1 and http.calls[0].priority == Priority.VIEW


def test_page_descriptor_skips_interactive_strips():
    a, _ = make()
    assert a.page_descriptor("v15", ticket=view()).items == ("1416",)
    assert a.page_descriptor("v16", ticket=view()).items == ("1525",)


@pytest.mark.parametrize("key", ["", "1", "v0", "v01", "v-1", "v1/x", "v999"])
def test_bad_unit_keys(key: str):
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.page_descriptor(key, ticket=view())
    assert e.value.code == "not_found"


def test_fetch_page_reads_the_strip_json_once_then_the_image():
    a, http = make()
    t = view()
    d = a.page_descriptor("v1", ticket=t)
    img = a.fetch_page("v1", d, 0, ticket=t)
    a.fetch_page("v1", d, 0, ticket=t)
    assert img.data == b"\xff\xd8x" and img.media_type == "image/jpeg"
    assert [c.url for c in http.calls[1:]] == [f"{BASE}/1/info.0.json", IMG1, IMG1]
    assert http.calls[1].host_classes == ("api",) and http.calls[2].host_classes == ("images",)
    assert all(c.priority == Priority.VIEW for c in http.calls)


@pytest.mark.parametrize(
    "img",
    [
        "https://imgs.xkcd.com/comics/",
        "https://evil.example/comics/a.png",
        "http://imgs.xkcd.com/comics/a.png",
        "https://imgs.xkcd.com/other/a.png",
        "https://imgs.xkcd.com/comics/a.svg",
        None,
    ],
)
def test_fetch_page_refuses_a_strip_without_a_static_image(img):
    url = f"{BASE}/1/info.0.json"
    a, http = make({**ROUTES, ("GET", url): FakeResponse.json({"num": 1, "img": img})})
    d = a.page_descriptor("v1", ticket=view())
    with pytest.raises(SourceError) as e:
        a.fetch_page("v1", d, 0, ticket=view())
    assert e.value.code == "not_found" and http.calls[-1].url == url


@pytest.mark.parametrize("item", ["101", "1663", "../x", "", "01"])
def test_fetch_page_refuses_foreign_items(item: str):
    a, http = make({})
    d = PageDescriptor("v1", "x", "orig", (item,), "now")
    with pytest.raises(SourceError):
        a.fetch_page("v1", d, 0, ticket=view())
    with pytest.raises(SourceError) as e:
        a.fetch_page("v1", d, 3, ticket=view())
    assert e.value.code == "not_found" and not http.calls


def test_fetch_cover_only_comic_images():
    a, http = make()
    assert a.fetch_cover(IMG1, ticket=view()).data == b"\xff\xd8x"
    for bad in ("https://evil.example/comics/a.png", f"{BASE}/comics/a.png", "https://imgs.xkcd.com/x.png"):
        with pytest.raises(SourceError) as e:
            a.fetch_cover(bad, ticket=view())
        assert e.value.code == "forbidden_host"
    assert len(http.calls) == 1


@pytest.mark.parametrize("query", ["xkcd", "binary heart", "Family", "#99", "1416", "٩٩"])
def test_search_by_title_or_number(query: str):
    a, _ = make()
    r = a.search(query, 1, languages=["en", "ar"])
    assert [i.source_key for i in r.items] == ["xkcd"] and r.next_page is None


def test_search_misses_language_filter_and_page_two():
    a, http = make()
    assert a.search("zzzz", 1, languages=["en"]).items == ()
    assert a.search("1608", 1, languages=["en"]).items == ()
    n = len(http.calls)
    assert a.search("xkcd", 1, languages=["ar"]).items == ()
    assert a.search("xkcd", 2, languages=["en"]).items == ()
    assert len(http.calls) == n


def test_empty_archive_is_a_parse_error():
    a, _ = make({("GET", ARCHIVE): FakeResponse(body=b"<html></html>", media_type="text/html")})
    with pytest.raises(SourceError) as e:
        a.list_units("xkcd", "en")
    assert e.value.code == "parse_error"


def test_resolve_url():
    a, _ = make()
    for ok in (f"{BASE}/", f"{BASE}/614/", f"{BASE}/614", ARCHIVE):
        assert a.resolve_url(ok) == "xkcd"
    for bad in (
        "http://xkcd.com/614/",
        "https://evil.example/614/",
        f"{BASE}/personal/",
        f"{BASE}:8443/614/",
        "not a url",
    ):
        assert a.resolve_url(bad) is None


def test_latest_is_the_one_work_and_needs_no_request():
    a, http = make({})
    res = a.latest(1)
    assert res.next_page is None and not http.calls
    assert res.items == a.search("xkcd", 1, languages=["en"]).items
    item = res.items[0]
    assert (item.source_key, item.title, item.creator) == ("xkcd", "xkcd", "Randall Munroe")
    assert item.cover_url == defaults.XKCD_COVER_URL
    assert a.latest(1, ticket=Ticket(Priority.BACKGROUND)).items == res.items


@pytest.mark.parametrize("page", [0, 2, defaults.LATEST_MAX_PAGE + 1])
def test_latest_has_one_page(page: int):
    a, http = make({})
    assert a.latest(page).items == () and a.latest(page).next_page is None and not http.calls


def test_book_file_is_a_capability_error():
    a, _ = make()
    with pytest.raises(SourceError) as e:
        a.book_file("v1")
    assert e.value.code == "capability"


@pytest.mark.parametrize("query", ["", "   ", "kc", "xk"])
def test_empty_or_partial_queries_do_not_match_the_work(query: str):
    a, _ = make()
    assert a.search(query, 1, languages=["en"]).items == ()


def test_regional_english_profile_language_matches():
    a, _ = make()
    assert a.search("xkcd", 1, languages=["en-GB"]).items


def test_a_strip_without_an_image_is_left_out_afterwards():
    url = f"{BASE}/1/info.0.json"
    a, http = make(
        {**ROUTES, ("GET", url): FakeResponse.json({"num": 1, "img": "https://imgs.xkcd.com/comics/"})}
    )
    d = a.page_descriptor("v1", ticket=view())
    with pytest.raises(SourceError):
        a.fetch_page("v1", d, 0, ticket=view())
    again = a.page_descriptor("v1", ticket=view())
    assert "1" not in again.items and again.version != d.version
    assert a.list_units("xkcd", "en").units[0].page_count == len(again.items)
    n = len(http.calls)
    with pytest.raises(SourceError) as e:
        a.fetch_page("v1", d, 0, ticket=view())
    assert e.value.code == "not_found" and len(http.calls) == n


def test_concurrent_callers_fetch_the_archive_once_and_raise_the_holder():
    a, http = make()
    entered, release = threading.Event(), threading.Event()
    real = http.get_text
    tickets: list[Ticket] = []

    def slow(url: str, **kw):
        tickets.append(kw["priority"])
        entered.set()
        release.wait(5)
        return real(url, **kw)

    http.get_text = slow
    first = threading.Thread(
        target=a.page_descriptor, args=("v1",), kwargs={"ticket": Ticket(Priority.BACKGROUND)}
    )
    first.start()
    assert entered.wait(5)
    second = threading.Thread(target=a.page_descriptor, args=("v1",), kwargs={"ticket": view()})
    second.start()
    deadline = time.monotonic() + 2
    while tickets[0].priority != Priority.VIEW and time.monotonic() < deadline:
        time.sleep(0.01)
    raised = tickets[0].priority
    release.set()
    first.join(5)
    second.join(5)
    assert len(tickets) == 1 and raised == Priority.VIEW
