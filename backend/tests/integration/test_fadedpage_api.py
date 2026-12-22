"""Faded Page over the real governed stack (egress -> robots -> governor -> SourceHttp on a MockTransport) and the
reader API: search from the local index, resolve, one unit, the EPUB read as spine items."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.fadedpage import FadedPageAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "fadedpage"
KEY = "20140519"


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.log: list[str] = []
        self.adapter = FadedPageAdapter(data_dir=tmp_path / "idx")
        self.rig = Rig(
            tmp_path / "fp",
            self._handle,
            hosts=defaults.FADEDPAGE_HOSTS,
            classes=self.adapter.host_classes,
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        path, query = req.url.path, req.url.query.decode()
        if path == "/robots.txt":
            return httpx.Response(
                200, content=(FX / "robots.txt").read_bytes(), headers={"content-type": "text/plain"}
            )
        self.log.append(f"{path}?{query}" if query else path)
        files = {
            "/allbooks.php": "allbooks_1.html",
            "/allbooks.php?range=4&n=8": "allbooks_2.html",
            f"/showbook.php?pid={KEY}": f"showbook_{KEY}.html",
        }
        name = files.get(self.log[-1])
        if name:
            return httpx.Response(
                200, content=(FX / name).read_bytes(), headers={"content-type": "text/html"}
            )
        if self.log[-1] == f"/link.php?file={KEY}.epub":
            return httpx.Response(
                200, content=(FX / "book.epub").read_bytes(), headers={"content-type": "application/epub+zip"}
            )
        return httpx.Response(404)


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, World]]:
    config = Config(data_dir=tmp_path / "data")
    world = World(tmp_path)
    world.adapter.start_build()
    assert world.adapter.wait_built(30)
    app = create_app(config, registry=SimpleRegistry([world.adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        yield c, world
        conn.close()


def until(client: TestClient, url: str, timeout: float = 10.0) -> tuple[int, dict]:  # type: ignore[type-arg]
    end = time.monotonic() + timeout
    while True:
        r = client.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            return r.status_code, r.json()
        time.sleep(0.02)


def test_search_resolve_and_read_the_epub(api: tuple[TestClient, World]) -> None:
    c, world = api
    before = len(world.log)
    r = c.get("/api/sources/fadedpage/search", params={"q": "flatland"})
    assert r.status_code == 200
    assert [i["source_key"] for i in r.json()["items"]] == [KEY]
    assert [p for p in world.log[before:] if not p.endswith("cover.jpg")] == []  # covers load behind
    r = c.post("/api/works/resolve", json={"source_id": "fadedpage", "source_key": KEY})
    assert r.status_code == 201
    track = r.json()["track_id"]
    body = c.get(f"/api/tracks/{track}/units").json()
    end = time.monotonic() + 10
    while body["catalog"]["refreshing"] and time.monotonic() < end:
        time.sleep(0.05)
        body = c.get(f"/api/tracks/{track}/units").json()
    (unit,) = body["units"]
    assert unit["availability"] == "available"
    assert c.get(f"/api/reader/units/{unit['id']}").json()["kind"] == "epub"
    status, man = until(c, f"/api/reader/units/{unit['id']}/book")
    assert status == 200 and man["spine"]
    assert "Upward, not Northward" in c.get(man["spine"][0]["url"]).text
    assert not any("csearc" in p for p in world.log)
