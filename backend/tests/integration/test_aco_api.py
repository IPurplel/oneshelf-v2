"""E20/E22/E26/E29/E30 over the real Arabic Collections Online adapter, offline.

The adapter runs through the real governed stack (egress policy -> robots -> governor -> SourceHttp) on an
``httpx.MockTransport`` with a fake clock; bodies are recorded fixtures under ``tests/fixtures/sources/aco``
(provenance in docs/source-ledger/aco.md); the PDF is a tiny synthetic file and rendering is faked.
"""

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
from oneshelf.reader.pdf_types import FAKE_PDF_ASPECTS, FakePdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.aco import AcoAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "aco"
KEY = "princeton_aco000379"
BASE = "https://aco.dlib.nyu.edu"
LO = f"https://mc.dlib.nyu.edu/files/books/{KEY}/{KEY}_lo.pdf"
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.log: list[str] = []
        self.pdf = PDF
        self.adapter = AcoAdapter()
        self.rig = Rig(
            tmp_path / "rig", self._handle, hosts=defaults.ACO_HOSTS, classes=self.adapter.host_classes
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if req.url.path == "/robots.txt":
            name = "robots-aco.txt" if req.url.host == "aco.dlib.nyu.edu" else "robots-mc.txt"
            return httpx.Response(200, text=(FX / name).read_text(), headers={"content-type": "text/plain"})
        self.log.append(url)
        html = {"content-type": "text/html; charset=utf-8"}
        if url == f"{BASE}/search?q=%D9%84%D8%B3%D8%A7%D9%86":
            return httpx.Response(200, content=(FX / "search_lisan.html").read_bytes(), headers=html)
        if url == f"{BASE}/search?q={KEY}":
            return httpx.Response(200, content=(FX / "search_by_id.html").read_bytes(), headers=html)
        if url == LO:
            return httpx.Response(200, content=self.pdf, headers={"content-type": "application/pdf"})
        return httpx.Response(404)


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, World, FakePdfRenderer]]:
    world = World(tmp_path)
    config = Config(data_dir=tmp_path / "data")
    renderer = FakePdfRenderer()
    app = create_app(config, registry=SimpleRegistry([world.adapter]), pdf_renderer=renderer)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        conn.close()
        yield c, world, renderer


def until_ready(c: TestClient, url: str, timeout: float = 10.0) -> tuple[int, Any]:
    end = time.monotonic() + timeout
    while True:
        r = c.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            return r.status_code, r.json()
        time.sleep(0.02)


def _resolve(c: TestClient) -> dict[str, Any]:
    r = c.post("/api/works/resolve", json={"source_id": "aco", "source_key": KEY, "language": "ar"})
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def test_e18_lists_aco_with_search(api: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, _, _ = api
    [item] = [i for i in c.get("/api/sources").json()["items"] if i["id"] == "aco"]
    assert "search" in item["capabilities"] and item["status"] == "ok"


def test_e20_search_prefers_arabic_title(api: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, _, _ = api
    r = c.get("/api/sources/aco/search", params={"q": "لسان"})
    assert r.status_code == 200
    body = r.json()
    assert body["items"][0]["source_key"] == KEY and body["items"][0]["title"] == "الجياد الناشطة"
    assert body["next_page"] == 2


def test_e22_e26_work_and_one_unit(api: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, world, _ = api
    res = _resolve(c)
    w = c.get(f"/api/works/{res['work_id']}").json()
    assert w["title"] == "الجياد الناشطة"
    units = c.get(f"/api/tracks/{res['track_id']}/units").json()
    assert [u["availability"] for u in units["units"]] == ["available"]
    assert world.log == [f"{BASE}/search?q={KEY}"]  # work + units from one request


def test_e29_e30_pdf_opens_as_rtl_pages(api: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, world, _ = api
    res = _resolve(c)
    uid = c.get(f"/api/tracks/{res['track_id']}/units").json()["units"][0]["id"]
    ctx = c.get(f"/api/reader/units/{uid}").json()  # E29
    assert ctx["kind"] == "pages" and ctx["page_source"] == "pdf" and ctx["reading_direction"] == "rtl"
    status, body = until_ready(c, f"/api/reader/units/{uid}/pages")  # E30
    assert status == 200 and body["count"] == len(FAKE_PDF_ASPECTS)
    assert [u for u in world.log if "mc.dlib" in u] == [LO]
    r = c.get(f"/api/reader/units/{uid}/pages/0?hint=view")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
