"""E18/E20/E22/E26 over the real 3asq and Noor Book adapters, offline.

The adapters run through the real governed stack (egress policy -> robots -> governor -> SourceHttp) on an
``httpx.MockTransport`` with a fake clock; every page body is a recorded fixture under
``tests/fixtures/sources/{3asq,noorbook}``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.noorbook import NoorBookAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.threeasq import ThreeAsqAdapter
from tests import factories
from tests.integration._catalog_helpers import set_filter
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources"
THREE = "https://3asq.online"
NOOR = "https://www.noor-book.com"
HTML = {"content-type": "text/html; charset=UTF-8"}


def page(name: str, source: str) -> httpx.Response:
    return httpx.Response(200, content=(FX / source / name).read_bytes(), headers=HTML)


def robots(name: str, source: str) -> httpx.Response:
    return httpx.Response(200, text=(FX / source / name).read_text(), headers={"content-type": "text/plain"})


class World:
    """Both adapters bound to rigs that route by URL; ``log`` is every non-robots request as (clock, method, url)."""

    def __init__(self, tmp_path: Path, *, threeasq_robots: str, noor_robots: str) -> None:
        self.log: list[tuple[float, str, str]] = []
        self.noor_down = False
        self.noor_visitor_check = False
        self.three_chapter_pages = False  # serve chapter.html for any one-piece chapter; its images stay 404
        self.threeasq = ThreeAsqAdapter()
        self.noorbook = NoorBookAdapter()
        self.three_rig = Rig(
            tmp_path / "t",
            lambda r: self._handle(r, "3asq", threeasq_robots, self.three_rig),
            hosts=defaults.THREEASQ_HOSTS,
            classes=self.threeasq.host_classes,
        )
        self.noor_rig = Rig(
            tmp_path / "n",
            lambda r: self._handle(r, "noorbook", noor_robots, self.noor_rig),
            hosts=defaults.NOORBOOK_HOSTS,
            classes=self.noorbook.host_classes,
        )
        self.threeasq.bind_http(self.three_rig.http)
        self.noorbook.bind_http(self.noor_rig.http)

    def _handle(self, req: httpx.Request, source: str, robots_file: str, rig: Rig) -> httpx.Response:
        url = str(req.url)
        if req.url.path == "/robots.txt":
            return robots(robots_file, source)
        self.log.append((rig.clock(), req.method, url))
        if source == "noorbook" and self.noor_down:
            raise httpx.ConnectError("down", request=req)
        if source == "noorbook" and self.noor_visitor_check:
            return httpx.Response(403, text="<html>", headers={**HTML, "cf-mitigated": "challenge"})
        if source == "noorbook":
            if url == f"{NOOR}/?search_for=white":
                return page("search.html", "noorbook")
            return httpx.Response(404)
        routes = {
            f"{THREE}/?s=baki&post_type=wp-manga": "search.html",
            f"{THREE}/manga/one-piece/": "series.html",
            f"{THREE}/manga/one-piece/ajax/chapters/?t=1": "chapters-paged-1.html",
            f"{THREE}/manga/one-piece/ajax/chapters/?t=2": "chapters-paged-2.html",
            f"{THREE}/manga/one-piece/ajax/chapters/?t=3": "chapters-end.html",
        }
        name = routes.get(url)
        if name is None and self.three_chapter_pages and url.startswith(f"{THREE}/manga/one-piece/"):
            name = "chapter.html"
        return page(name, "3asq") if name else httpx.Response(404)

    def requests(self, source_host: str) -> list[tuple[float, str, str]]:
        return [e for e in self.log if source_host in e[2]]


@pytest.fixture
def make_world(tmp_path: Path) -> Callable[..., World]:
    def go(threeasq_robots: str = "robots-allow-all.txt", noor_robots: str = "robots-allow-all.txt") -> World:
        return World(tmp_path, threeasq_robots=threeasq_robots, noor_robots=noor_robots)

    return go


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "data")


def serve(world: World, config: Config) -> Iterator[tuple[TestClient, Any]]:
    app = create_app(config, registry=SimpleRegistry([world.threeasq, world.noorbook]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        yield c, (conn, p)
        conn.close()


@pytest.fixture
def api(make_world: Callable[..., World], config: Config) -> Iterator[tuple[TestClient, World, Any]]:
    world = make_world()
    for c, extra in serve(world, config):
        yield c, world, extra


def test_e20_search_3asq(api: tuple[TestClient, World, Any]) -> None:
    c, _, _ = api
    r = c.get("/api/sources/3asq/search", params={"q": "baki"})
    assert r.status_code == 200
    body = r.json()
    keys = [i["source_key"] for i in body["items"]]
    assert "baki-dou" in keys and "slam-dunk-2" in keys
    assert body["source_id"] == "3asq" and body["items"][0]["title"]


def test_e20_search_noorbook(api: tuple[TestClient, World, Any]) -> None:
    c, _, _ = api
    r = c.get("/api/sources/noorbook/search", params={"q": "white"})
    assert r.status_code == 200
    items = r.json()["items"]
    assert items and items[0]["title"] == "الليالي البيضاء"
    assert items[0]["source_key"] == "/كتاب-الليالي-البيضاء-دوستويفسكي-pdf"
    assert items[0]["content_type"] == "book"


def test_e22_resolve_then_e26_progressive_chapter_list(api: tuple[TestClient, World, Any]) -> None:
    c, world, _ = api
    r = c.post("/api/works/resolve", json={"source_id": "3asq", "source_key": "one-piece", "language": "ar"})
    assert r.status_code == 201
    track = r.json()["track_id"]
    assert c.get(f"/api/works/{r.json()['work_id']}").status_code == 200
    first = c.get(f"/api/tracks/{track}/units").json()
    end = time.monotonic() + 10
    body = first
    while body["catalog"]["refreshing"] and time.monotonic() < end:
        time.sleep(0.05)
        body = c.get(f"/api/tracks/{track}/units").json()
    assert body["catalog"]["complete"] is True and body["catalog"]["refreshing"] is False
    assert [u["number"] for u in body["units"]] == ["1153", "1154", "1195", "1196", "1197"]
    ajax = [e for e in world.requests("3asq.online") if "/ajax/" in e[2]]
    assert [(m, u.rsplit("=", 1)[1]) for _, m, u in ajax] == [("POST", "1"), ("POST", "2"), ("POST", "3")]


def test_robots_disallowing_ajax_sends_no_post(make_world: Callable[..., World], config: Config) -> None:
    world = make_world(threeasq_robots="robots-disallow-ajax.txt")
    for c, _ in serve(world, config):
        r = c.post(
            "/api/works/resolve", json={"source_id": "3asq", "source_key": "one-piece", "language": "ar"}
        )
        assert r.status_code == 201
        c.get(f"/api/tracks/{r.json()['track_id']}/units")
        time.sleep(0.3)
        assert [e for e in world.log if e[1] == "POST"] == []
        assert any(
            u == f"{THREE}/manga/one-piece/" for _, _, u in world.log
        )  # the work page itself is allowed


def test_crawl_delay_5_is_respected_on_the_fake_clock(
    make_world: Callable[..., World], config: Config
) -> None:
    world = make_world(threeasq_robots="robots-crawl-delay.txt", noor_robots="robots-crawl-delay.txt")
    for c, _ in serve(world, config):
        assert c.get("/api/sources/3asq/search", params={"q": "baki"}).status_code == 200
        assert c.get("/api/sources/noorbook/search", params={"q": "white"}).status_code == 200
        c.post("/api/works/resolve", json={"source_id": "3asq", "source_key": "one-piece", "language": "ar"})
        for host in ("3asq.online", "noor-book.com"):
            # covers are their own host class, on their own background lane
            times = [t for t, _, u in world.requests(host) if not re.search(r"\.(jpe?g|png|webp)", u)]
            assert len(times) >= 1
            gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
            assert all(g >= 5.0 - 1e-6 for g in gaps), (host, gaps)
        assert len(world.requests("3asq.online")) >= 2  # search + work page, spaced by the clock only


def test_3asq_page_image_removed_upstream_is_a_not_found_problem(
    api: tuple[TestClient, World, Any],
) -> None:
    c, world, _ = api
    world.three_chapter_pages = True
    r = c.post("/api/works/resolve", json={"source_id": "3asq", "source_key": "one-piece", "language": "ar"})
    units_url = f"/api/tracks/{r.json()['track_id']}/units"
    body = c.get(units_url).json()
    end = time.monotonic() + 10
    while (not body["units"] or body["catalog"]["refreshing"]) and time.monotonic() < end:
        time.sleep(0.05)
        body = c.get(units_url).json()
    unit_id = body["units"][0]["id"]
    r = c.get(f"/api/reader/units/{unit_id}/pages/0")
    assert r.status_code == 404
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json()["code"] == "NOT_FOUND"
    assert any("/wp-content/uploads/" in url for _, _, url in world.log)  # the image itself was asked for


def test_noorbook_unavailable_shows_in_e18_and_search_is_503(api: tuple[TestClient, World, Any]) -> None:
    c, world, _ = api
    world.noor_down = True
    r = c.get("/api/sources/noorbook/search", params={"q": "white"})
    assert r.status_code == 503 and r.json()["code"] == "SOURCE_UNAVAILABLE"
    [n] = [i for i in c.get("/api/sources").json()["items"] if i["id"] == "noorbook"]
    assert n["status"] == "unavailable"


def test_noorbook_visitor_check_reaches_the_reader_as_a_reason(api: tuple[TestClient, World, Any]) -> None:
    """The site answers, but asks for a human: the search says so, so the app can offer the reader's own browser."""
    client, world, _ = api
    world.noor_visitor_check = True
    r = client.get("/api/sources/noorbook/search", params={"q": "الليالي البيضاء"})
    assert r.status_code == 503
    assert (r.json()["code"], r.json()["reason"]) == ("SOURCE_UNAVAILABLE", "visitor_check")
    # the search screen asks several sites over one connection (E100): the reason travels there too
    many = client.get("/api/search", params={"q": "الليالي البيضاء", "source": ["noorbook"]})
    assert many.json()["problem"]["reason"] == "visitor_check"


def test_e18_says_where_a_site_can_be_searched_by_hand(api: tuple[TestClient, World, Any]) -> None:
    client, _, _ = api
    by_id = {s["id"]: s for s in client.get("/api/sources").json()["items"]}
    assert by_id["noorbook"]["search_url"] == f"{NOOR}/?search_for="
    assert by_id["3asq"]["search_url"] is None


def test_both_sources_visible_under_any_content_filter(api: tuple[TestClient, World, Any]) -> None:
    c, _, (conn, profile) = api
    for ratings in (["safe"], ["safe", "suggestive", "erotica", "pornographic"]):
        set_filter(conn, profile.id, ratings)
        items = {i["id"]: i for i in c.get("/api/sources").json()["items"]}
        assert items["3asq"]["enabled"] and items["noorbook"]["enabled"]
        assert items["3asq"]["rated"] is False and items["noorbook"]["rated"] is False
        assert c.get("/api/sources/3asq/search", params={"q": "baki"}).json()["items"]
        assert c.get("/api/sources/noorbook/search", params={"q": "white"}).json()["items"]
