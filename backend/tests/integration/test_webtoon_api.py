"""E20 (pasted URL), E22, E26 over the real WEBTOON adapter on a MockTransport, offline."""

from __future__ import annotations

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
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.webtoon import WebtoonAdapter
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "webtoon"
WWW = "https://www.webtoons.com"
LIST_URL = f"{WWW}/en/fantasy/tower-of-god/list?title_no=95"
API = "https://m.webtoons.com/api/v1/webtoon/95/episodes?pageSize=30&cursor="


class World:
    def __init__(self, tmp_path: Path, *, m_robots: str = "robots-m-allow.txt") -> None:
        self.log: list[str] = []
        self.m_robots = m_robots
        self.adapter = WebtoonAdapter()
        self.rig = Rig(
            tmp_path / "w",
            self._handle,
            hosts=defaults.WEBTOON_HOSTS,
            classes=self.adapter.host_classes,
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if req.url.path == "/robots.txt":
            name = "robots-www.txt" if req.url.host == "www.webtoons.com" else self.m_robots
            return httpx.Response(200, text=(FX / name).read_text(), headers={"content-type": "text/plain"})
        self.log.append(url)
        routes = {
            LIST_URL: ("list.html", "text/html; charset=UTF-8"),
            f"{WWW}/en/episodeList?titleNo=95": ("list.html", "text/html; charset=UTF-8"),
            API + "0": ("episodes.json", "application/json"),
            API + "30": ("episodes-2.json", "application/json"),
            API + "60": ("episodes-3.json", "application/json"),
            API + "90": ("episodes-empty.json", "application/json"),
        }
        hit = routes.get(url)
        if hit is None:
            return httpx.Response(404)
        return httpx.Response(200, content=(FX / hit[0]).read_bytes(), headers={"content-type": hit[1]})


@pytest.fixture
def make_api(tmp_path: Path) -> Callable[..., Iterator[tuple[TestClient, World, Any]]]:
    def go(access: str, **kw: str) -> Iterator[tuple[TestClient, World, Any]]:
        world = World(tmp_path, **kw)
        config = Config(data_dir=tmp_path / "data")
        app = create_app(config, registry=SimpleRegistry([world.adapter]))
        with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
            conn = connect(config.db_path)
            app.state.registry.apply(conn, "webtoon", enabled=None, settings={"access": access})
            p = factories.make_profile(conn)
            c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
            yield c, world, p
            conn.close()

    return go


def _resolve(c: TestClient) -> dict[str, Any]:
    r = c.post("/api/works/resolve", json={"source_id": "webtoon", "source_key": "en:95", "language": "en"})
    assert r.status_code == 201, r.text
    return r.json()


def test_e20_pasted_url_gives_one_listing_and_no_search(make_api: Callable[..., Any]) -> None:
    for c, world, _ in make_api("link"):
        r = c.get("/api/sources/webtoon/search", params={"q": LIST_URL})
        assert r.status_code == 200
        body = r.json()
        assert body["resolved_from_url"] is True
        assert [i["source_key"] for i in body["items"]] == ["en:95"]
        assert body["items"][0]["title"] == "Tower of God"
        r = c.get("/api/sources/webtoon/search", params={"q": "tower"})
        assert r.status_code == 409 and r.json()["code"] == "CAPABILITY_UNAVAILABLE"
        assert not any("search" in u for u in world.log)


def test_e22_e26_at_link_is_one_external_unit(make_api: Callable[..., Any]) -> None:
    for c, world, _ in make_api("link"):
        c.get("/api/sources/webtoon/search", params={"q": LIST_URL})
        w = _resolve(c)
        body = c.get(f"/api/tracks/{w['track_id']}/units").json()
        assert [u["availability"] for u in body["units"]] == ["external"]
        assert body["units"][0]["external_url"] == LIST_URL
        assert body["catalog"]["complete"] is True
        assert not any("/api/" in u for u in world.log)


def test_e26_at_catalog_is_progressive_and_complete(make_api: Callable[..., Any]) -> None:
    for c, world, _ in make_api("catalog"):
        w = _resolve(c)
        body = c.get(f"/api/tracks/{w['track_id']}/units").json()
        end = time.monotonic() + 10
        while body["catalog"]["refreshing"] and time.monotonic() < end:
            time.sleep(0.05)
            body = c.get(f"/api/tracks/{w['track_id']}/units").json()
        assert body["catalog"]["complete"] is True
        assert len(body["units"]) == 8
        assert {u["availability"] for u in body["units"]} == {"external"}
        assert [u for u in world.log if "/api/" in u] == [API + c_ for c_ in ("0", "30", "60", "90")]


def test_robots_disallowing_api_falls_back_to_link_unit(make_api: Callable[..., Any]) -> None:
    for c, world, _ in make_api("catalog", m_robots="robots-m-disallow-api.txt"):
        w = _resolve(c)
        body: dict[str, Any] = {}
        end = time.monotonic() + 10
        while time.monotonic() < end:
            body = c.get(f"/api/tracks/{w['track_id']}/units").json()
            if not body["catalog"]["refreshing"]:
                break
            time.sleep(0.05)
        assert [u["unit_type"] for u in body["units"]] == ["one_shot"]
        assert [u for u in world.log if "/api/" in u] == []
