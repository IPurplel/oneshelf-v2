"""E20/E22/E26 (and, with the book-file flag, E29/E32) over the real Safahat adapter, offline.

The adapter runs through the real governed stack (egress policy -> robots -> governor -> SourceHttp) on an
``httpx.MockTransport`` with a fake clock; page bodies are recorded fixtures under ``tests/fixtures/sources/safahat``.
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
from oneshelf.settings import defaults
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.safahat import SafahatAdapter
from tests import factories
from tests.fixtures.epub import build
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "safahat"
HTML = {"content-type": "text/html; charset=UTF-8"}
BID = "24716913"
SEARCH = "https://www.safahat.org/search/keyword/%D8%AA%D8%A7%D8%B1%D9%8A%D8%AE/"


class World:
    def __init__(self, tmp_path: Path, *, files: bool) -> None:
        self.log: list[str] = []
        self.epub = build.valid()
        self.adapter = SafahatAdapter(book_files=files)
        self.rig = Rig(
            tmp_path / "s", self._handle, hosts=defaults.SAFAHAT_HOSTS, classes=self.adapter.host_classes
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if req.url.path == "/robots.txt":
            return httpx.Response(
                200, text=(FX / "robots.txt").read_text(), headers={"content-type": "text/plain"}
            )
        self.log.append(url)
        if url == SEARCH:
            return httpx.Response(200, content=(FX / "search.html").read_bytes(), headers=HTML)
        if url == f"https://www.safahat.org/books/{BID}/":
            return httpx.Response(200, content=(FX / "book-signin.html").read_bytes(), headers=HTML)
        if url == f"https://downloads.hindawi.org/books/{BID}.epub":
            return httpx.Response(200, content=self.epub, headers={"content-type": "application/epub+zip"})
        return httpx.Response(404)


def serve(tmp_path: Path, *, files: bool) -> Iterator[tuple[TestClient, World]]:
    world = World(tmp_path, files=files)
    config = Config(data_dir=tmp_path / "data")
    app = create_app(config, registry=SimpleRegistry([world.adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        yield c, world
        conn.close()


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, World]]:
    yield from serve(tmp_path, files=False)


@pytest.fixture
def api_files(tmp_path: Path) -> Iterator[tuple[TestClient, World]]:
    yield from serve(tmp_path, files=True)


def resolve(c: TestClient) -> dict[str, Any]:
    r = c.post("/api/works/resolve", json={"source_id": "safahat", "source_key": BID, "language": "ar"})
    assert r.status_code == 201
    return r.json()  # type: ignore[no-any-return]


def units(c: TestClient, track: str) -> dict[str, Any]:
    body = c.get(f"/api/tracks/{track}/units").json()
    end = time.monotonic() + 10
    while body["catalog"]["refreshing"] and time.monotonic() < end:
        time.sleep(0.05)
        body = c.get(f"/api/tracks/{track}/units").json()
    return body  # type: ignore[no-any-return]


def test_e20_arabic_search(api: tuple[TestClient, World]) -> None:
    c, _ = api
    r = c.get("/api/sources/safahat/search", params={"q": "تاريخ"})
    assert r.status_code == 200
    body = r.json()
    assert body["source_id"] == "safahat" and len(body["items"]) == 5
    assert body["items"][0]["title"] == "التفسير الموضوعي للقرآن الكريم"
    assert body["items"][0]["creator"] == "حسن حنفي" and body["items"][0]["source_key"] == "75705282"


def test_e20_url_query_resolves_the_hindawi_form(api: tuple[TestClient, World]) -> None:
    c, _ = api
    r = c.get("/api/sources/safahat/search", params={"q": f"https://www.hindawi.org/books/{BID}/"})
    assert r.status_code == 200
    assert [i["source_key"] for i in r.json()["items"]] == [BID]


def test_e22_e26_unit_is_external_without_the_flag(api: tuple[TestClient, World]) -> None:
    c, _ = api
    created = resolve(c)
    assert c.get(f"/api/works/{created['work_id']}").json()["title"] == "مئذنة الجامع الأبيض في الرملة"
    body = units(c, created["track_id"])
    (u,) = body["units"]
    assert body["catalog"]["complete"] is True
    assert u["availability"] == "external" and u["external_url"] == f"https://www.safahat.org/books/{BID}/"


def test_with_the_flag_the_epub_is_read_in_oneshelf(api_files: tuple[TestClient, World]) -> None:
    c, world = api_files
    created = resolve(c)
    (u,) = units(c, created["track_id"])["units"]
    assert u["availability"] == "available"
    ctx = c.get(f"/api/reader/units/{u['id']}").json()  # E29
    assert ctx["kind"] == "epub"
    url = f"/api/reader/units/{u['id']}/book"  # E32
    end = time.monotonic() + 10
    r = c.get(url)
    assert r.status_code in (200, 202)
    while r.status_code == 202 and time.monotonic() < end:
        time.sleep(0.02)
        r = c.get(url)
    assert r.status_code == 200 and r.json()["spine"]
    downloads = [u for u in world.log if u.endswith(".epub")]
    assert downloads == [f"https://downloads.hindawi.org/books/{BID}.epub"]
