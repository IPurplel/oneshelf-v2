"""OpenITI over the real governed stack (egress -> robots -> governor -> SourceHttp on a MockTransport) and the
reader API: search from the local index, resolve, one unit, the text converted to an EPUB and read as spine items
(E29 kind epub)."""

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
from oneshelf.sources.openiti import OpenItiAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "openiti"
KEY = "0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa.Shamela0027097-ara1"
TEXT_PATH = (
    f"/OpenITI/RELEASE/v2025.1.9/data/0378IbnIsmacilWarraq/0378IbnIsmacilWarraq.MajlisFiFadlYawmCarafa/{KEY}"
)


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.log: list[str] = []
        self.adapter = OpenItiAdapter(data_dir=tmp_path / "idx")
        self.rig = Rig(
            tmp_path / "oi",
            self._handle,
            hosts=defaults.OPENITI_HOSTS,
            classes=self.adapter.host_classes,
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/robots.txt":
            return httpx.Response(
                404
            )  # RFC 9309: unavailable = allow all (what raw.githubusercontent.com answers)
        self.log.append(path)
        if path.endswith(".tsv"):
            return httpx.Response(
                200, content=(FX / "metadata_sample.tsv").read_bytes(), headers={"content-type": "text/plain"}
            )
        if path == TEXT_PATH:
            return httpx.Response(200, content=(FX / "MajlisFiFadlYawmCarafa.mARkdown").read_bytes(), headers={"content-type": "text/plain; charset=utf-8"})  # fmt: skip
        return httpx.Response(404)


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, World]]:
    config = Config(data_dir=tmp_path / "data")
    world = World(tmp_path)
    world.adapter.start_build()
    assert world.adapter.wait_built(10)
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


def test_search_comes_from_the_local_index(api: tuple[TestClient, World]) -> None:
    c, world = api
    before = len(world.log)
    r = c.get("/api/sources/openiti/search", params={"q": "مجلس فضل يوم عرفه"})
    assert r.status_code == 200
    assert [i["source_key"] for i in r.json()["items"]] == [KEY]
    assert len(world.log) == before  # no request for a search


def test_resolve_units_and_read_the_epub(api: tuple[TestClient, World]) -> None:
    c, world = api
    r = c.post("/api/works/resolve", json={"source_id": "openiti", "source_key": KEY, "language": "ar"})
    assert r.status_code == 201
    work = c.get(f"/api/works/{r.json()['work_id']}").json()
    assert work["title"] == "مجلس في فضل يوم عرفة"
    track = r.json()["track_id"]
    body = c.get(f"/api/tracks/{track}/units").json()
    end = time.monotonic() + 10
    while body["catalog"]["refreshing"] and time.monotonic() < end:
        time.sleep(0.05)
        body = c.get(f"/api/tracks/{track}/units").json()
    (unit,) = body["units"]
    assert unit["availability"] == "available" and unit["unit_type"] == "one_shot"
    ctx = c.get(f"/api/reader/units/{unit['id']}").json()
    assert ctx["kind"] == "epub"
    status, man = until(c, f"/api/reader/units/{unit['id']}/book")
    assert status == 200 and len(man["spine"]) >= 1
    page = c.get(man["spine"][0]["url"])
    assert page.status_code == 200 and "صوم يوم عرفة" in page.text and "<script" not in page.text
    assert world.log.count(TEXT_PATH) == 1
