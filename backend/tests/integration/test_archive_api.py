"""E20/E22/E26/E29/E30 over the real Internet Archive adapter, offline.

Runs through the real governed stack (egress policy -> robots -> governor -> SourceHttp) on an
``httpx.MockTransport`` with a fake clock. The download redirects to a data node like the real site.
Fixtures: tests/fixtures/sources/archive (provenance in docs/source-ledger/archive.md).
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.reader.pdf_types import FAKE_PDF_ASPECTS, FakePdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.archive import ArchiveAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "archive"
ID = "taalam-altadawul-hisham-ramadan"
NODE = "ia800407.us.archive.org"
FILE = quote("تعلم التداول.pdf")
PDF = b"%PDF-1.4\n" + b"0" * 128


class World:
    def __init__(self, tmp_path: Path, *, meta: dict[str, Any] | None = None, node_robots: str = "") -> None:
        self.log: list[str] = []
        self.meta = meta or json.loads((FX / "metadata.json").read_text(encoding="utf-8"))
        self.node_robots = node_robots or "User-agent: *\nDisallow:\n"
        self.adapter = ArchiveAdapter()
        self.rig = Rig(
            tmp_path / "rig", self._handle, hosts=defaults.ARCHIVE_HOSTS, classes=self.adapter.host_classes
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            txt = (
                "User-agent: *\nDisallow: /control/\nDisallow: /report/\n"
                if req.url.host == "archive.org"
                else self.node_robots
            )
            return httpx.Response(200, text=txt, headers={"content-type": "text/plain"})
        url = str(req.url)
        self.log.append(url)
        js = {"content-type": "application/json"}
        if req.url.path == "/advancedsearch.php":
            return httpx.Response(200, content=(FX / "search.json").read_bytes(), headers=js)
        if req.url.path == f"/metadata/{ID}":
            return httpx.Response(200, content=json.dumps(self.meta).encode(), headers=js)
        if req.url.host == "archive.org" and req.url.raw_path.decode() == f"/download/{ID}/{FILE}":
            return httpx.Response(302, headers={"location": f"https://{NODE}/22/items/{ID}/{FILE}"})
        if req.url.host == NODE:
            return httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"})
        return httpx.Response(404)


def serve(world: World, tmp_path: Path) -> Iterator[tuple[TestClient, FakePdfRenderer]]:
    config = Config(data_dir=tmp_path / "data")
    renderer = FakePdfRenderer()
    app = create_app(config, registry=SimpleRegistry([world.adapter]), pdf_renderer=renderer)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        conn.close()
        yield c, renderer


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, World, FakePdfRenderer]]:
    world = World(tmp_path)
    for c, r in serve(world, tmp_path):
        yield c, world, r


def until_ready(c: TestClient, url: str, timeout: float = 10.0) -> tuple[int, Any]:
    end = time.monotonic() + timeout
    while True:
        r = c.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            return r.status_code, r.json()
        time.sleep(0.02)


def _resolve(c: TestClient) -> Any:
    return c.post("/api/works/resolve", json={"source_id": "archive", "source_key": ID, "language": "ar"})


def test_e20_search_sends_licence_filter_and_pages(api: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, world, _ = api
    r = c.get("/api/sources/archive/search", params={"q": "تداول"})
    assert r.status_code == 200
    body = r.json()
    assert body["items"][0]["content_type"] == "book" and body["next_page"] == 2
    (url,) = [u for u in world.log if "advancedsearch" in u]
    assert "licenseurl" in url and "inlibrary" in url and "mediatype%3Atexts" in url


def test_e22_paste_url_resolves_the_key(api: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, _, _ = api
    r = c.get("/api/sources/archive/search", params={"q": f"https://archive.org/details/{ID}"})
    assert r.status_code == 200 and [i["source_key"] for i in r.json()["items"]] == [ID]


def test_e22_e26_e29_e30_pdf_opens_as_rtl_pages(api: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, world, _ = api
    res = _resolve(c)
    assert res.status_code == 201, res.text
    w = c.get(f"/api/works/{res.json()['work_id']}").json()
    assert w["title"] == "تعلم التداول"
    units = c.get(f"/api/tracks/{res.json()['track_id']}/units").json()
    assert [u["availability"] for u in units["units"]] == ["available"]
    uid = units["units"][0]["id"]
    ctx = c.get(f"/api/reader/units/{uid}").json()
    assert ctx["kind"] == "pages" and ctx["page_source"] == "pdf" and ctx["reading_direction"] == "rtl"
    status, body = until_ready(c, f"/api/reader/units/{uid}/pages")
    assert status == 200 and body["count"] == len(FAKE_PDF_ASPECTS)
    assert any(u.startswith(f"https://{NODE}/") for u in world.log)  # the redirect was followed
    assert len([u for u in world.log if "/metadata/" in u]) <= 2  # work + catalogue share the cache


def test_pasted_item_without_licence_is_not_found(tmp_path: Path) -> None:
    meta = json.loads((FX / "metadata.json").read_text(encoding="utf-8"))
    del meta["metadata"]["licenseurl"]
    world = World(tmp_path, meta=meta)
    for c, _ in serve(world, tmp_path):
        r = _resolve(c)
        assert r.status_code == 404, r.text
        assert world.log and not any("/download/" in u for u in world.log)


def test_data_node_robots_disallowing_files_makes_the_book_unreadable(tmp_path: Path) -> None:
    world = World(tmp_path, node_robots="User-agent: *\nDisallow: /\n")
    for c, _ in serve(world, tmp_path):
        res = _resolve(c)
        uid = c.get(f"/api/tracks/{res.json()['track_id']}/units").json()["units"][0]["id"]
        status, _ = until_ready(c, f"/api/reader/units/{uid}/pages")
        assert status >= 400
        assert any("/download/" in u for u in world.log)  # archive.org itself allowed it ...
        assert not any(u.startswith(f"https://{NODE}/") for u in world.log)  # ... the node's robots did not


@pytest.mark.parametrize("node", ["dn721604.ca.archive.org", "dn760105.eu.archive.org"])
def test_download_redirect_to_a_regional_data_node_is_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, node: str
) -> None:
    # archive.org/download/ redirects to US, Canadian and European data nodes (seen live 2026-12-22).
    monkeypatch.setattr(sys.modules[__name__], "NODE", node)
    world = World(tmp_path)
    for c, _ in serve(world, tmp_path):
        res = _resolve(c)
        uid = c.get(f"/api/tracks/{res.json()['track_id']}/units").json()["units"][0]["id"]
        status, body = until_ready(c, f"/api/reader/units/{uid}/pages")
        assert status == 200, body
        assert any(u.startswith(f"https://{node}/") for u in world.log)
