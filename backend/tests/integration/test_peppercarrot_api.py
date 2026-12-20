"""Pepper&Carrot through the API and the reader (E29 kind pages, E30 page_source images, E31 page bytes), offline:
the real adapter on the governed stack over a MockTransport, with the recorded robots.txt and listing fixtures."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.peppercarrot import PepperCarrotAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "peppercarrot"
IMAGES = Path(__file__).parent.parent / "fixtures" / "images"
BASE = "https://www.peppercarrot.com"
PAGES = {
    f"{BASE}/ar/webcomics/peppercarrot.html": "list-ar.html",
    f"{BASE}/en/webcomics/peppercarrot.html": "list-en.html",
    f"{BASE}/ar/webcomic/ep07_The-Wish.html": "episode-ar-ep07.html",
}


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.log: list[str] = []
        self.adapter = PepperCarrotAdapter()
        self.jpeg = (IMAGES / "valid.jpg").read_bytes()

        def handle(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/robots.txt":
                return httpx.Response(
                    200, text=(FX / "robots.txt").read_text(), headers={"content-type": "text/plain"}
                )
            url = str(req.url)
            self.log.append(url)
            if "/0_sources/" in url and url.endswith(".jpg"):
                return httpx.Response(200, content=self.jpeg, headers={"content-type": "image/jpeg"})
            name = PAGES.get(url)
            if name is None:
                return httpx.Response(404)
            return httpx.Response(
                200, content=(FX / name).read_bytes(), headers={"content-type": "text/html; charset=UTF-8"}
            )

        self.rig = Rig(
            tmp_path / "r", handle, hosts=defaults.PEPPERCARROT_HOSTS, classes=self.adapter.host_classes
        )
        self.adapter.bind_stack(type("S", (), {"http": self.rig.http, "close": lambda s: None})())  # type: ignore[arg-type]


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, World]]:
    config = Config(data_dir=tmp_path / "data")
    world = World(tmp_path)
    app = create_app(config, registry=SimpleRegistry([world.adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        conn.close()
        yield c, world


def units(c: TestClient, track: str) -> dict[str, Any]:
    end = time.monotonic() + 10
    while True:
        body = c.get(f"/api/tracks/{track}/units").json()
        if not body["catalog"]["refreshing"] or time.monotonic() > end:
            return body  # type: ignore[no-any-return]
        time.sleep(0.05)


def test_search_resolve_and_pages_read_through_the_reader(api: tuple[TestClient, World]) -> None:
    c, world = api
    r = c.get("/api/sources/peppercarrot/search", params={"q": "pepper", "lang": "ar"})
    assert r.status_code == 200
    assert [i["source_key"] for i in r.json()["items"]] == ["ar"]
    r = c.post("/api/works/resolve", json={"source_id": "peppercarrot", "source_key": "ar", "language": "ar"})
    assert r.status_code == 201
    body = units(c, r.json()["track_id"])
    assert body["catalog"]["complete"] is True and len(body["units"]) == 5
    assert {u["availability"] for u in body["units"]} == {"available"}
    uid = next(u["id"] for u in body["units"] if u["number"] == "7")

    unit = c.get(f"/api/reader/units/{uid}")  # E29
    ctx = unit.json()
    assert unit.status_code == 200 and ctx["kind"] == "pages" and ctx["page_source"] == "images"
    assert ctx["reading_direction"] == "ltr"
    pages = c.get(f"/api/reader/units/{uid}/pages")  # E30
    assert pages.status_code == 200
    assert len(pages.json()["pages"]) == 7
    img = c.get(f"/api/reader/units/{uid}/pages/0?hint=view")  # E31, passes core.imagecheck
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert img.content == world.jpeg
    assert not any("/cache/" in u for u in world.log)
    assert all(u.startswith(BASE) for u in world.log)
