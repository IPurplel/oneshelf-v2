"""E20/E22/E26/E29/E32 over the real Standard Ebooks adapter, offline.

The adapter runs through the real governed stack (egress policy -> robots -> governor -> SourceHttp) on an
``httpx.MockTransport`` with a fake clock; page bodies are the (synthetic, see the ledger) fixtures under
``tests/fixtures/sources/standardebooks``.
"""

from __future__ import annotations

import io
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.fake import _epub
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.standardebooks import StandardEbooksAdapter
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "standardebooks"
BASE = "https://standardebooks.org"
KEY = "arthur-conan-doyle/the-adventures-of-sherlock-holmes"
HTML = {"content-type": "text/html; charset=utf-8"}
REPO = "arthur-conan-doyle_the-adventures-of-sherlock-holmes"
SOURCE_HOST = "codeload.github.com"
SOURCE_PATH = f"/standardebooks/{REPO}/zip/refs/heads/master"
DISALLOW_SOURCES = "User-agent: *\nDisallow: /standardebooks/\n"


def source_archive(epub: bytes) -> bytes:
    """The GitHub archive of a book's repository: the unpacked EPUB under ``<repo>-master/src/``."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(epub)) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as w:
        w.writestr(f"{REPO}-master/LICENSE.md", "CC0")
        for info in z.infolist():
            w.writestr(f"{REPO}-master/src/{info.filename}", z.read(info))
    return out.getvalue()


class World:
    def __init__(self, tmp_path: Path, robots: str) -> None:
        self.log: list[tuple[str, str]] = []
        self.adapter = StandardEbooksAdapter()
        self._robots = robots
        self.rig = Rig(
            tmp_path / "se",
            self._handle,
            hosts=defaults.STANDARDEBOOKS_HOSTS,
            classes=self.adapter.host_classes,
        )
        self.adapter.bind_http(self.rig.http)

    def _handle(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=self._robots, headers={"content-type": "text/plain"})
        self.log.append((req.method, str(req.url)))
        path = req.url.path
        if path == "/ebooks" and req.url.params.get("query") == "sherlock":
            name = "search-page2.html" if req.url.params.get("page") == "2" else "search.html"
            return httpx.Response(200, content=(FX / name).read_bytes(), headers=HTML)
        if path == f"/ebooks/{KEY}":
            return httpx.Response(200, content=(FX / "ebook.html").read_bytes(), headers=HTML)
        if req.url.host == SOURCE_HOST and path == SOURCE_PATH:
            return httpx.Response(
                200, content=source_archive(_epub("The Adventures of Sherlock Holmes", "en", False, 3)),
                headers={"content-type": "application/zip"},
            )  # fmt: skip
        return httpx.Response(404)


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "data")


def serve(world: World, config: Config) -> Iterator[TestClient]:
    app = create_app(config, registry=SimpleRegistry([world.adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        yield c
        conn.close()


@pytest.fixture
def make_world(tmp_path: Path, config: Config) -> Callable[[str], Iterator[tuple[TestClient, World]]]:
    def go(robots: str = "User-agent: *\nDisallow: /honeypot\n") -> Iterator[tuple[TestClient, World]]:
        world = World(tmp_path, robots)
        for c in serve(world, config):
            yield c, world

    return go


@pytest.fixture
def api(make_world: Callable[..., Iterator[tuple[TestClient, World]]]) -> Iterator[tuple[TestClient, World]]:
    yield from make_world()


def until(client: TestClient, url: str, timeout: float = 10.0) -> tuple[int, dict]:  # type: ignore[type-arg]
    end = time.monotonic() + timeout
    while True:
        r = client.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            return r.status_code, r.json()
        time.sleep(0.02)


def test_e20_search_and_paging(api: tuple[TestClient, World]) -> None:
    c, _ = api
    r = c.get("/api/sources/standardebooks/search", params={"q": "sherlock"})
    assert r.status_code == 200
    body = r.json()
    assert body["items"][0]["source_key"] == KEY and body["items"][0]["content_type"] == "book"
    assert "fyodor-dostoevsky/crime-and-punishment/constance-garnett" in [
        i["source_key"] for i in body["items"]
    ]
    assert body["next_page"] == 2
    page2 = c.get("/api/sources/standardebooks/search", params={"q": "sherlock", "page": 2}).json()
    assert [i["source_key"] for i in page2["items"]] == ["edgar-allan-poe/short-fiction"]
    assert page2["next_page"] is None


def test_e22_resolve_url_e26_units_e29_context_e32_epub(api: tuple[TestClient, World]) -> None:
    c, world = api
    r = c.post(
        "/api/works/resolve", json={"source_id": "standardebooks", "source_key": KEY, "language": "en"}
    )
    assert r.status_code == 201
    track = r.json()["track_id"]
    assert c.get(f"/api/works/{r.json()['work_id']}").json()["title"] == "The Adventures of Sherlock Holmes"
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
    assert status == 200 and len(man["spine"]) == 3
    assert c.get(man["spine"][0]["url"]).status_code == 200
    assert [m for m, u in world.log if SOURCE_HOST in u] == ["GET"]  # one archive download per open
    assert not [u for _, u in world.log if "/downloads/" in u]  # never the site's donation-page link


def test_e22_paste_url_resolves_the_key(api: tuple[TestClient, World]) -> None:
    c, _ = api
    r = c.get("/api/sources/standardebooks/search", params={"q": f"{BASE}/ebooks/{KEY}"})
    assert r.status_code == 200
    assert [i["source_key"] for i in r.json()["items"]] == [KEY]


def test_robots_disallowing_the_source_archive_makes_the_book_unreadable(
    make_world: Callable[..., Iterator[tuple[TestClient, World]]],
) -> None:
    for c, world in make_world(DISALLOW_SOURCES):
        r = c.post(
            "/api/works/resolve", json={"source_id": "standardebooks", "source_key": KEY, "language": "en"}
        )
        track = r.json()["track_id"]
        (unit,) = c.get(f"/api/tracks/{track}/units").json()["units"]
        status, _ = until(c, f"/api/reader/units/{unit['id']}/book")
        assert status >= 400  # the book never becomes readable
        assert not [u for _, u in world.log if SOURCE_HOST in u]  # robots gate: nothing fetched
