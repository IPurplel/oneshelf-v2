from __future__ import annotations

import gzip
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.gutenberg import GutenbergAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.search_cache import SearchCache
from tests.fakes.source_http import FakeResponse, FakeSourceHttp
from tests.integration._catalog_helpers import fake_of

FX = Path(__file__).parent.parent / "fixtures" / "sources" / "gutenberg"

AsProfile = Callable[..., str]


def test_requires_a_profile(client: TestClient) -> None:
    assert client.get("/api/sources").status_code in (401, 409)


def test_list_sources_e18(client: TestClient, member: ProfileRow, as_profile: AsProfile) -> None:
    as_profile(client, member)
    items = client.get("/api/sources").json()["items"]
    [fake] = [i for i in items if i["id"] == "fake"]
    assert fake["rated"] is True and fake["enabled"] is True and fake["status"] == "ok"
    assert set(fake["capabilities"]) == {"search", "work", "catalog", "pages", "book_file", "latest"}


def test_status_unavailable_and_search_503(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    fake_of(app).set_status("unavailable", "tls")
    [fake] = [i for i in client.get("/api/sources").json()["items"] if i["id"] == "fake"]
    assert (fake["status"], fake["status_detail"]) == ("unavailable", "tls")
    r = client.get("/api/sources/fake/search", params={"q": "fake"})
    assert r.status_code == 503 and r.json()["code"] == "SOURCE_UNAVAILABLE"


def test_rated_only_for_mangadex_and_fake(tmp_path: Path) -> None:
    from oneshelf.sources.registry import build_registry

    reg = build_registry(Config(data_dir=tmp_path, fake_sources=True))
    from oneshelf.api.sources import source_info

    assert {i: source_info(reg, i).rated for i in reg.ids()} == {
        **dict.fromkeys(defaults.COLLECTIONS, False),
        "mangadex": True,
        "3asq": False,
        "noorbook": False,
        "gutenberg": False,
        "safahat": False,
        "standardebooks": False,
        "webtoon": False,
        "tapas": False,
        "archive": False,
        "openiti": False,
        "aco": False,
        "peppercarrot": False,
        "nasa": False,
        "tomorrows": False,
        "scidev": False,
        "enwikisource": False,
        "arwikiquote": False,
        "enwikiquote": False,
        "blackjack": True,
        "grisebouille": False,
        "mimieunice": False,
        "wikisource": False,
        "fadedpage": False,
        "xkcd": False,
        "sandraandwoo": False,
        "freenovels": False,
        "dieselsweeties": False,
        "scp": True,  # horror fiction
        "pgau": False,
        "positivenegatives": False,
        "untcomics": False,
        "revoy": False,
        "local": False,
        "fake": True,
    }


def test_patch_source_owner_guard(
    client: TestClient,
    owner: ProfileRow,
    member: ProfileRow,
    as_profile: AsProfile,
    as_owner: Callable[[TestClient], str],
) -> None:
    as_profile(client, member)
    r = client.patch("/api/sources/fake", json={"enabled": False})
    assert r.status_code == 403 and r.json()["code"] == "OWNER_REQUIRED"
    as_owner(client)
    r = client.patch("/api/sources/fake", json={"enabled": False})
    assert r.status_code == 200 and r.json()["enabled"] is False and r.json()["status"] == "disabled"
    r = client.get("/api/sources/fake/search", params={"q": "fake"})
    assert r.status_code == 409 and r.json()["code"] == "SOURCE_DISABLED"
    assert client.patch("/api/sources/nope", json={"enabled": True}).status_code == 404


def test_patch_invalid_settings_422(
    client: TestClient, owner: ProfileRow, as_owner: Callable[[TestClient], str]
) -> None:
    as_owner(client)
    r = client.patch("/api/sources/fake", json={"settings": {"content_ratings": ["safe"]}})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"


def test_search_happy_and_pagination(client: TestClient, member: ProfileRow, as_profile: AsProfile) -> None:
    as_profile(client, member)
    r = client.get("/api/sources/fake/search", params={"q": "fake", "lang": ["en", "ar"]})
    assert r.status_code == 200
    body = r.json()
    assert body["source_id"] == "fake" and body["page"] == 1 and body["resolved_from_url"] is False
    keys = [i["source_key"] for i in body["items"]]
    assert keys[0] == "fake-manga" and body["items"][0]["cover_id"]
    assert client.get(f"/api/covers/{body['items'][0]['cover_id']}").status_code == 200


def test_search_validation(client: TestClient, member: ProfileRow, as_profile: AsProfile) -> None:
    as_profile(client, member)
    for params in ({"q": ""}, {"q": "x" * 201}, {"q": "x", "page": 0}, {"q": "x", "page": 51}):
        r = client.get("/api/sources/fake/search", params=params)
        assert r.status_code == 422, params
        assert r.json()["code"] == "VALIDATION_FAILED"
    assert client.get("/api/sources/nope/search", params={"q": "x"}).status_code == 404


def test_search_url_resolves_one_work_or_422(
    client: TestClient, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    r = client.get("/api/sources/fake/search", params={"q": "https://fake.test/works/fake-book"})
    assert r.status_code == 200
    body = r.json()
    assert body["resolved_from_url"] is True and [i["source_key"] for i in body["items"]] == ["fake-book"]
    r = client.get("/api/sources/fake/search", params={"q": "https://other.example/works/fake-book"})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    r = client.get("/api/sources/fake/search", params={"q": "http://fake.test/works/fake-book"})
    assert r.status_code == 422


def test_search_cache_ttl_filter_key_and_e19_clear(
    client: TestClient,
    app: FastAPI,
    conn: Any,
    owner: ProfileRow,
    member: ProfileRow,
    as_profile: AsProfile,
    as_owner: Callable[[TestClient], str],
) -> None:
    from oneshelf.library.catalog import CatalogService
    from tests.integration._catalog_helpers import set_filter

    t = [0.0]
    app.state.catalog_service = CatalogService(
        app.state.registry,
        app.state.caches,
        app.state.config.db_path,
        search_cache=SearchCache(ttl_s=600, clock=lambda: t[0]),
    )
    fake = fake_of(app)
    as_profile(client, member)
    q = {"q": "fake", "lang": ["en"]}
    client.get("/api/sources/fake/search", params=q)
    client.get("/api/sources/fake/search", params=q)
    assert len(fake.search_calls) == 1  # cached
    t[0] = 601
    client.get("/api/sources/fake/search", params=q)
    assert len(fake.search_calls) == 2  # expired
    set_filter(conn, member.id, ["safe", "suggestive", "erotica"])
    client.get("/api/sources/fake/search", params=q)
    assert len(fake.search_calls) == 3  # a different filter is a different key
    as_owner(client)
    client.patch("/api/sources/fake", json={"enabled": True})
    as_profile(client, member)
    client.get("/api/sources/fake/search", params=q)
    assert len(fake.search_calls) == 4  # E19 cleared the source's entries


# ---- E21 -------------------------------------------------------------------------------------
@pytest.fixture
def g_app(config: Config) -> tuple[FastAPI, GutenbergAdapter, FakeSourceHttp]:
    probe = GutenbergAdapter(http=FakeSourceHttp(), index_dir=config.sources_dir)
    http = FakeSourceHttp(
        {
            (
                "GET",
                "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz",
            ): FakeResponse(
                gzip.compress((FX / "pg_catalog_sample.csv").read_bytes()), media_type="application/gzip"
            )
        },
        classes=probe.host_classes,
    )
    g = GutenbergAdapter(http=http, index_dir=config.sources_dir)
    return create_app(config, registry=SimpleRegistry([FakeAdapter(), g])), g, http


def test_gutenberg_rebuild_e21_and_catalog_building(
    g_app: tuple[FastAPI, GutenbergAdapter, FakeSourceHttp], member: Any
) -> None:
    app, g, http = g_app
    from tests import factories

    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        from oneshelf.db.connection import connect

        conn = connect(app.state.config.db_path)
        owner, _ = factories.make_owner(conn)
        token = factories.make_session(
            conn, owner.id, pin_verified_at=__import__("oneshelf.core.clock", fromlist=["x"]).now_iso()
        )
        c.cookies.set("oneshelf_session", token)
        r = c.post("/api/sources/gutenberg/catalog/rebuild")
        assert r.status_code == 202 and r.json() == {"status": "building"}
        assert g.wait_built(10)
        r = c.get("/api/sources/gutenberg/search", params={"q": "franken"})
        assert r.status_code == 200 and r.json()["items"][0]["source_key"] == "84"
        assert r.json()["items"][0]["content_rating"] is None
        [gi] = [i for i in c.get("/api/sources").json()["items"] if i["id"] == "gutenberg"]
        assert gi["rated"] is False and gi["status"] == "ok"
        conn.close()


def test_the_owner_can_rebuild_any_source_with_a_catalogue(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    from oneshelf.core import clock
    from oneshelf.db.connection import connect
    from oneshelf.sources.scp import ScpAdapter
    from tests import factories

    asked: list[str] = []
    monkeypatch.setattr(ScpAdapter, "rebuild", lambda self: asked.append(self.info.id) or True)
    app = create_app(config, registry=SimpleRegistry([FakeAdapter(), ScpAdapter()]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(app.state.config.db_path)
        owner, _ = factories.make_owner(conn)
        token = factories.make_session(conn, owner.id, pin_verified_at=clock.now_iso())
        conn.close()
        c.cookies.set("oneshelf_session", token)
        r = c.post("/api/sources/scp/catalog/rebuild")
        assert r.status_code == 202 and r.json() == {"status": "building"}
        assert asked == ["scp"]
        assert c.post("/api/sources/nope/catalog/rebuild").status_code == 404
        r = c.post("/api/sources/fake/catalog/rebuild")
        assert (r.status_code, r.json()["code"]) == (409, "CAPABILITY_UNAVAILABLE")


def test_gutenberg_search_before_build_is_503_with_retry_after(
    g_app: tuple[FastAPI, GutenbergAdapter, FakeSourceHttp],
) -> None:
    import threading

    app, g, http = g_app
    from oneshelf.core import clock
    from oneshelf.db.connection import connect
    from tests import factories

    gate = threading.Event()
    real = http.download

    def slow(url: str, dest: Path, **kw: Any) -> int:
        gate.wait(5)
        return real(url, dest, **kw)

    http.download = slow  # type: ignore[method-assign]
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(app.state.config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        r = c.get("/api/sources/gutenberg/search", params={"q": "franken"})
        assert r.status_code == 503 and r.json()["code"] == "CATALOG_BUILDING"
        assert r.headers["retry-after"] == "30"
        [gi] = [i for i in c.get("/api/sources").json()["items"] if i["id"] == "gutenberg"]
        assert gi["status"] == "catalog_building"
        gate.set()
        g.wait_built(10)
        conn.close()
        _ = clock
