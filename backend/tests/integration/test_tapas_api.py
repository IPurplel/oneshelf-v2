"""E20/E22/E26/E29-adjacent behaviour over the real Tapas adapter, offline (governed stack on a MockTransport)."""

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
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.tapas import TapasAdapter
from tests import factories
from tests.unit.sources._http_helpers import Rig

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "tapas"
BASE = "https://tapas.io"
ROUTES = {
    f"{BASE}/series/534/info": ("series-info.html", "text/html; charset=utf-8"),
    f"{BASE}/series/534/episodes?page=1&sort=OLDEST&max_limit=20": (
        "episodes-locked.json",
        "application/json",
    ),
    f"{BASE}/series/534/episodes?page=2&sort=OLDEST&max_limit=20": (
        "episodes-empty.json",
        "application/json",
    ),
    f"{BASE}/episode/3477": ("episode.html", "text/html; charset=utf-8"),
}


@pytest.fixture(autouse=True)
def _read_built(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tapas `read` is built but disabled (O-12); these tests exercise the built path, so enable it here only."""
    monkeypatch.setattr("oneshelf.sources.tapas._READ_BUILT", True)


class World:
    def __init__(self, tmp_path: Path, robots: str) -> None:
        self.log: list[str] = []
        self.adapter = TapasAdapter()

        def handle(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/robots.txt":
                return httpx.Response(
                    200, text=(FX / robots).read_text(), headers={"content-type": "text/plain"}
                )
            url = str(req.url)
            self.log.append(url)
            hit = ROUTES.get(url)
            if hit is None:
                return httpx.Response(404)
            return httpx.Response(200, content=(FX / hit[0]).read_bytes(), headers={"content-type": hit[1]})

        self.rig = Rig(tmp_path / "r", handle, hosts=defaults.TAPAS_HOSTS, classes=self.adapter.host_classes)
        self.adapter.bind_stack(type("S", (), {"http": self.rig.http, "close": lambda s: None})())  # type: ignore[arg-type]


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "data")


def serve(tmp_path: Path, config: Config, robots: str) -> Iterator[tuple[TestClient, World]]:
    world = World(tmp_path, robots)
    app = create_app(config, registry=SimpleRegistry([world.adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        owner, _pin = factories.make_owner(conn)
        c.cookies.set(
            "oneshelf_session", factories.make_session(conn, owner.id, pin_verified_at=clock.now_iso())
        )
        yield c, world
        conn.close()


@pytest.fixture
def api(tmp_path: Path, config: Config) -> Iterator[tuple[TestClient, World]]:
    yield from serve(tmp_path, config, "robots-tapas.txt")


def units(c: TestClient, track: str) -> dict[str, Any]:
    body = c.get(f"/api/tracks/{track}/units").json()
    assert "catalog" in body, body
    end = time.monotonic() + 10
    while body["catalog"]["refreshing"] and time.monotonic() < end:
        time.sleep(0.05)
        body = c.get(f"/api/tracks/{track}/units").json()
    return body


def test_search_is_unavailable_and_info_lists_levels(api: tuple[TestClient, World]) -> None:
    c, _ = api
    [t] = [i for i in c.get("/api/sources").json()["items"] if i["id"] == "tapas"]
    assert t["access_levels"] == ["link", "catalog", "read"] and "search" not in t["capabilities"]
    r = c.get("/api/sources/tapas/search", params={"q": "groovy"})
    assert r.status_code == 409 and r.json()["code"] == "CAPABILITY_UNAVAILABLE"


def test_e20_pasted_url_resolves_one_listing_and_mature_does_not(api: tuple[TestClient, World]) -> None:
    c, _ = api
    r = c.get("/api/sources/tapas/search", params={"q": "https://tapas.io/series/534/info"})
    assert r.status_code == 200
    [item] = r.json()["items"]
    assert item["title"] == "Groovy, Kinda" and item["source_key"] == "534"
    r2 = c.get("/api/sources/tapas/search", params={"q": "https://tapas.io/mature/series/foo"})
    assert r2.status_code == 422 and "items" not in r2.json()


def resolve(c: TestClient) -> str:
    r = c.post("/api/works/resolve", json={"source_id": "tapas", "source_key": "534", "language": "en"})
    assert r.status_code == 201
    return str(r.json()["track_id"])


def test_e26_link_makes_one_external_unit_and_no_catalog_request(api: tuple[TestClient, World]) -> None:
    c, world = api
    body = units(c, resolve(c))
    assert [u["availability"] for u in body["units"]] == ["external"]
    assert not any("/episodes" in u for u in world.log)


def test_e26_catalog_level_lists_all_external(tmp_path: Path, config: Config) -> None:
    for c, _ in serve(tmp_path, config, "robots-tapas.txt"):
        assert c.patch("/api/sources/tapas", json={"settings": {"access": "catalog"}}).status_code == 200
        body = units(c, resolve(c))
        assert body["catalog"]["complete"] is True and len(body["units"]) == 4
        assert {u["availability"] for u in body["units"]} == {"external"}
        assert body["units"][0]["number"] == "1"


def test_e26_read_level_locked_episodes_stay_external_and_unfetched(tmp_path: Path, config: Config) -> None:
    for c, world in serve(tmp_path, config, "robots-tapas.txt"):
        assert c.patch("/api/sources/tapas", json={"settings": {"access": "read"}}).status_code == 200
        body = units(c, resolve(c))
        avail = {u["external_url"].rsplit("/", 1)[1]: u["availability"] for u in body["units"]}
        assert avail["3477"] == "available"
        assert {avail["3478"], avail["3479"], avail["3480"]} == {"external"}
        assert not any(u.endswith(("/episode/3478", "/episode/3479", "/episode/3480")) for u in world.log)


def test_invalid_access_is_422(api: tuple[TestClient, World]) -> None:
    c, _ = api
    r = c.patch("/api/sources/tapas", json={"settings": {"access": "all"}})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"


def test_robots_closing_episode_list_falls_back_to_link_unit(tmp_path: Path, config: Config) -> None:
    for c, world in serve(tmp_path, config, "robots-disallow-episodes.txt"):
        assert c.patch("/api/sources/tapas", json={"settings": {"access": "catalog"}}).status_code == 200
        body = units(c, resolve(c))
        assert not any("/episodes" in u for u in world.log)
        assert [u["availability"] for u in body["units"]] == ["external"] and body["catalog"]["complete"]
