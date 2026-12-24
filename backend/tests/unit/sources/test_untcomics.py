"""UNT Government Comics: a checked list of U.S. government comics, pages from each IIIF manifest."""

from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.sources.base import PageDescriptor, Priority, SourceError, Ticket
from oneshelf.sources.untcomics import UntComicsAdapter
from oneshelf.sources.untcomics_works import PS_ISSUES, PS_KEY, WORKS
from tests.fakes.source_http import FakeResponse, FakeSourceHttp

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "sources" / "untcomics"
BASE = "https://digital.library.unt.edu"
ID = "metadc2015666"  # "A Harvest of Hope"
MANIFEST = f"{BASE}/ark:/67531/{ID}/manifest/"
IMAGE = f"{BASE}/iiif/ark:/67531/{ID}/m1/1/full/max/0/default.jpg"


def make(*routes: tuple[tuple[str, str], FakeResponse]) -> tuple[UntComicsAdapter, FakeSourceHttp]:
    a = UntComicsAdapter()
    http = FakeSourceHttp(dict(routes), classes=a.host_classes)
    a.bind_http(http)
    return a, http


def manifest() -> tuple[tuple[str, str], FakeResponse]:
    return ("GET", MANIFEST), FakeResponse.from_file(FIX / f"manifest-{ID}.json")


def view() -> Ticket:
    return Ticket(Priority.VIEW)


def test_info() -> None:
    a, _ = make()
    assert a.info.id == "untcomics" and a.info.kinds == ("comic",) and a.info.languages == ("en",)
    assert a.info.capabilities == {"search", "work", "catalog", "pages", "latest"}


def test_budget_follows_the_robots_crawl_delay() -> None:
    a, _ = make()
    (c,) = a.host_classes
    assert c.rate_per_s <= 1 / 3 and c.burst == 1 and c.concurrency == 1


def test_the_list_is_consistent_and_leaves_out_what_is_not_free() -> None:
    ids = [w.key for w in WORKS] + [i.key for i in PS_ISSUES]
    assert len(ids) == len(set(ids))
    assert [i.number for i in PS_ISSUES] == sorted(i.number for i in PS_ISSUES)
    out = {
        "metadc2015667",  # marked Children's literature
        "metadc2015668",  # Federal Reserve Bank of New York: not the federal government
        "metadc2015671",  # Spanish only
        "metadc2015688",  # Captain America: Marvel's copyright notice
        "metadc2015698",  # Dennis the Menace
        "metadc2015741",  # Li'l Abner
        "metadc2015773",  # Peanuts
    }
    assert not out & set(ids)


def test_search_and_latest_need_no_request() -> None:
    a, http = make()
    r = a.search("harvest hope", 1, languages=["en"])
    assert [i.source_key for i in r.items] == [ID] and r.next_page is None
    assert r.items[0].title == "A Harvest of Hope" and r.items[0].content_type == "comic"
    assert r.items[0].cover_url == f"{BASE}/iiif/ark:/67531/{ID}/m1/1/full/300,/0/default.jpg"
    assert [i.source_key for i in a.search("preventive maintenance monthly", 1, languages=["en"]).items] == [
        PS_KEY
    ]
    assert a.search("harvest", 1, languages=["ar"]).items == ()
    first = a.latest(1)
    assert len(first.items) == 10 and first.next_page == 2
    seen, page = [], 1
    while page:
        got = a.latest(page)
        seen += [i.source_key for i in got.items]
        page = got.next_page
    assert sorted(seen) == sorted([w.key for w in WORKS] + [PS_KEY])
    assert not http.calls


def test_work_and_units() -> None:
    a, _ = make()
    w = a.get_work(ID)
    assert w.reading_direction == "ltr" and w.source_url == f"{BASE}/ark:/67531/{ID}/"
    assert "public domain" in (w.description or "").lower()
    (u,) = a.list_units(ID, "en").units
    assert u.source_key == ID and u.unit_type == "one_shot" and u.published_at == "1962"
    ps = a.list_units(PS_KEY, "en").units
    assert len(ps) == len(PS_ISSUES) and ps[0].number == str(PS_ISSUES[0].number)
    assert ps[0].source_key == PS_ISSUES[0].key and ps[0].unit_type == "chapter"
    assert a.list_units(ID, "ar").units == ()
    with pytest.raises(SourceError):
        a.get_work("metadc2015688")


def test_resolve_url() -> None:
    a, _ = make()
    assert a.resolve_url(f"{BASE}/ark:/67531/{ID}/") == ID
    assert a.resolve_url(f"{BASE}/ark:/67531/{ID}/m1/3/") == ID
    assert a.resolve_url(f"{BASE}/ark:/67531/{PS_ISSUES[3].key}/") == PS_KEY
    assert a.resolve_url(f"{BASE}/ark:/67531/metadc2015688/") is None
    assert a.resolve_url(f"https://example.org/ark:/67531/{ID}/") is None


def test_pages_come_from_the_iiif_manifest() -> None:
    a, http = make(manifest(), (("GET", IMAGE), FakeResponse(body=b"\xff\xd8img", media_type="image/jpeg")))
    d = a.page_descriptor(ID, ticket=view())
    assert d.items == ("m1/1", "m1/2")
    got = a.fetch_page(ID, d, 0, ticket=view())
    assert got.data == b"\xff\xd8img" and got.media_type == "image/jpeg"
    assert [c.url for c in http.calls] == [MANIFEST, IMAGE]


def test_pages_refuse_what_is_not_listed() -> None:
    a, http = make()
    with pytest.raises(SourceError):
        a.page_descriptor("metadc2015688", ticket=view())
    bad = PageDescriptor(ID, "v", "orig", ("../../x",), "2026-12-24T00:00:00.000Z")
    with pytest.raises(SourceError):
        a.fetch_page(ID, bad, 0, ticket=view())
    with pytest.raises(SourceError):
        a.fetch_cover("https://example.org/a.jpg", ticket=view())
    assert not http.calls


def test_a_manifest_without_pictures_is_an_error() -> None:
    a, _ = make((("GET", MANIFEST), FakeResponse.json({"sequences": []})))
    with pytest.raises(SourceError) as e:
        a.page_descriptor(ID, ticket=view())
    assert e.value.code == "unavailable"
