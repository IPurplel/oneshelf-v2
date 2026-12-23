"""E20/E22/E26/E29/E30 over the real arXiv adapter, offline, in both modes.

The adapter runs through the real governed stack (egress policy -> robots -> governor -> SourceHttp) on an
``httpx.MockTransport`` with a fake clock; bodies are recorded or synthetic fixtures under
``tests/fixtures/sources/arxiv`` (provenance in docs/source-ledger/arxiv.md).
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
from oneshelf.sources.arxiv import ArxivAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "arxiv"
API = "https://export.arxiv.org/api/query"


class World:
    def __init__(self, tmp_path: Path, *, reduced: bool, robots: str = "robots-arxiv.txt") -> None:
        self.log: list[tuple[float, str]] = []
        self.adapter = ArxivAdapter(reduced=reduced)
        self.rig = Rig(
            tmp_path / "rig",
            lambda r: self._handle(r, robots),
            hosts=defaults.ARXIV_HOSTS,
            classes=self.adapter.host_classes,
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request, robots: str) -> httpx.Response:
        url = str(req.url)
        if req.url.path == "/robots.txt":
            name = robots if req.url.host == "arxiv.org" else "robots-export-allow.txt"
            return httpx.Response(200, text=(FX / name).read_text(), headers={"content-type": "text/plain"})
        self.log.append((self.rig.clock(), url))
        atom = {"content-type": "application/atom+xml"}
        if url == f"{API}?search_query=all:diffusion&start=0&max_results=20":
            return httpx.Response(200, content=(FX / "search.xml").read_bytes(), headers=atom)
        if url == f"{API}?id_list=1109.2262":
            return httpx.Response(200, content=(FX / "work.xml").read_bytes(), headers=atom)
        if url == "https://arxiv.org/abs/1109.2262":
            return httpx.Response(
                200, content=(FX / "abs.html").read_bytes(), headers={"content-type": "text/html"}
            )
        if url == "https://arxiv.org/pdf/1109.2262":
            return httpx.Response(
                200, content=(FX / "paper.pdf").read_bytes(), headers={"content-type": "application/pdf"}
            )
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
def full(tmp_path: Path) -> Iterator[tuple[TestClient, World, FakePdfRenderer]]:
    world = World(tmp_path, reduced=False)
    for c, r in serve(world, tmp_path):
        yield c, world, r


@pytest.fixture
def reduced(tmp_path: Path) -> Iterator[tuple[TestClient, World, FakePdfRenderer]]:
    world = World(tmp_path, reduced=True)
    for c, r in serve(world, tmp_path):
        yield c, world, r


def until_ready(c: TestClient, url: str, timeout: float = 10.0) -> tuple[int, Any]:
    end = time.monotonic() + timeout
    while True:
        r = c.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            return r.status_code, r.json()
        time.sleep(0.02)


def test_e18_lists_arxiv_with_search_in_full_mode(full: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, _, _ = full
    [item] = [i for i in c.get("/api/sources").json()["items"] if i["id"] == "arxiv"]
    assert "search" in item["capabilities"] and item["status"] == "ok"


def test_e20_search(full: tuple[TestClient, World, FakePdfRenderer]) -> None:
    c, _, _ = full
    r = c.get("/api/sources/arxiv/search", params={"q": "diffusion"})
    assert r.status_code == 200
    body = r.json()
    assert body["items"][0]["source_key"] == "1109.2262" and body["items"][0]["content_type"] == "paper"
    assert body["next_page"] == 2


def test_e20_link_paste_works_in_reduced_mode_and_search_is_absent(
    reduced: tuple[TestClient, World, FakePdfRenderer],
) -> None:
    c, world, _ = reduced
    [item] = [i for i in c.get("/api/sources").json()["items"] if i["id"] == "arxiv"]
    assert "search" not in item["capabilities"]
    assert c.get("/api/sources/arxiv/search", params={"q": "diffusion"}).status_code == 409
    r = c.get("/api/sources/arxiv/search", params={"q": "https://arxiv.org/pdf/1109.2262v1"})
    assert r.status_code == 200 and [i["source_key"] for i in r.json()["items"]] == ["1109.2262"]
    assert all("export.arxiv.org" not in u for _, u in world.log)  # reduced mode never touches /api


def _resolve(c: TestClient) -> dict[str, Any]:
    r = c.post("/api/works/resolve", json={"source_id": "arxiv", "source_key": "1109.2262", "language": "en"})
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


@pytest.mark.parametrize("mode", ["full", "reduced"])
def test_e22_e26_work_and_one_unit(mode: str, request: pytest.FixtureRequest) -> None:
    c, world, _ = request.getfixturevalue(mode)
    res = _resolve(c)
    w = c.get(f"/api/works/{res['work_id']}").json()
    assert w["title"].startswith("Diffusion in LanCoIn3n+2") and w["content_type"] == "paper"
    units = c.get(f"/api/tracks/{res['track_id']}/units").json()
    assert [u["availability"] for u in units["units"]] == ["available"]
    assert units["catalog"]["complete"] is True
    paths = [u for _, u in world.log]
    if mode == "full":
        assert paths == [f"{API}?id_list=1109.2262"]  # work + units from one cached request
    else:
        assert paths == ["https://arxiv.org/abs/1109.2262"]


@pytest.mark.parametrize("mode", ["full", "reduced"])
def test_e29_e30_pdf_opens_as_pages(mode: str, request: pytest.FixtureRequest) -> None:
    c, world, renderer = request.getfixturevalue(mode)
    res = _resolve(c)
    uid = c.get(f"/api/tracks/{res['track_id']}/units").json()["units"][0]["id"]
    ctx = c.get(f"/api/reader/units/{uid}").json()  # E29
    assert ctx["kind"] == "pages" and ctx["page_source"] == "pdf" and ctx["reading_direction"] == "ltr"
    status, body = until_ready(c, f"/api/reader/units/{uid}/pages")  # E30: 202 preparing, then the pages
    assert status == 200 and body["count"] == len(FAKE_PDF_ASPECTS)
    assert [p["aspect"] for p in body["pages"]] == list(FAKE_PDF_ASPECTS)
    pdfs = [u for _, u in world.log if "/pdf/" in u]
    assert pdfs == ["https://arxiv.org/pdf/1109.2262"]
    r = c.get(f"/api/reader/units/{uid}/pages/0?hint=view")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


def test_two_pdf_downloads_are_15_seconds_apart_on_the_fake_clock(
    tmp_path: Path,
) -> None:
    world = World(tmp_path, reduced=False)
    from oneshelf.sources.base import Priority, Ticket

    t = Ticket(Priority.VIEW)
    for i in range(2):
        world.adapter.fetch_book(
            world.adapter.book_file("1109.2262"), tmp_path / f"{i}.pdf", max_bytes=10**9, ticket=t
        )
    times = [ts for ts, u in world.log if "/pdf/" in u]
    assert len(times) == 2 and times[1] - times[0] >= 15.0 - 1e-6


def test_robots_disallowing_api_still_reaches_the_owner_excepted_query_api(
    tmp_path: Path,
) -> None:
    # owner exception 2026-12-23 (defaults.ROBOTS_OWNER_EXCEPTIONS): /api/query passes a robots disallow
    world = World(tmp_path, reduced=False)
    world.rig.requests.clear()

    def deny(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=(FX / "robots-export-disallow-api.txt").read_text())
        world.log.append((0, str(req.url)))
        return httpx.Response(404)

    rig = Rig(tmp_path / "deny", deny, hosts=defaults.ARXIV_HOSTS, classes=world.adapter.host_classes)
    world.adapter.bind_http(rig.http)
    for c, _ in serve(world, tmp_path):
        r = c.get("/api/sources/arxiv/search", params={"q": "diffusion"})
        assert r.json().get("code") != "ROBOTS_DISALLOWED"
        assert world.log and all("/api/query?" in url for _, url in world.log)
