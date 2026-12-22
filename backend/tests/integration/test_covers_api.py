from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.library import catalog_read, catalog_write
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError
from tests.integration._catalog_helpers import fake_of

AsProfile = Callable[..., str]
URL = "https://fake.test/covers/fake-manga.png"


def register(conn: Any, url: str = URL, source: str = "fake") -> str:
    from oneshelf.db.connection import transaction

    with transaction(conn):
        return catalog_write.register_cover(conn, source, url)


def recorded(conn: Any, cid: str) -> None:
    """The ``covers`` row is written off the request path, a moment after the picture was served."""
    end = time.monotonic() + 5
    while time.monotonic() < end:
        row = catalog_write.get_cover(conn, cid)
        if row is not None and row.fetched_at:
            return
        time.sleep(0.01)
    raise AssertionError("the fetched cover was never recorded")


def test_cover_served_with_headers_and_cached(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    cid = register(conn)
    r = client.get(f"/api/covers/{cid}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"] == "sandbox; default-src 'none'"
    assert r.headers["cache-control"] == "private, max-age=604800, immutable"
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
    recorded(conn, cid)
    row = catalog_write.get_cover(conn, cid)
    assert row is not None and row.fetched_at and row.media_type == "image/png" and row.file_name

    n = len([c for c in fake_of(app).calls if c[0] == "fetch_cover"])
    again = client.get(f"/api/covers/{cid}")
    assert again.headers["x-oneshelf-cache"] == "ram" and again.content == r.content
    assert len([c for c in fake_of(app).calls if c[0] == "fetch_cover"]) == n


def test_cover_cache_hit_writes_nothing_and_opens_no_db(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    cid = register(conn)
    client.get(f"/api/covers/{cid}")
    recorded(conn, cid)
    before = catalog_write.get_cover(conn, cid)
    changes = conn.total_changes
    traced: list[str] = []
    from oneshelf.db import connection as dbc

    orig = dbc.connect
    opened: list[int] = []

    def spy(path: Any) -> Any:
        opened.append(1)
        return orig(path)

    dbc.connect = spy  # type: ignore[assignment]
    try:
        r = client.get(f"/api/covers/{cid}")
    finally:
        dbc.connect = orig  # type: ignore[assignment]
    assert r.status_code == 200 and r.headers["x-oneshelf-cache"] == "ram"
    assert catalog_write.get_cover(conn, cid) == before  # last_used_at unchanged
    assert conn.total_changes == changes and traced == []


def test_unknown_cover_404(client: TestClient, member: ProfileRow, as_profile: AsProfile) -> None:
    as_profile(client, member)
    r = client.get("/api/covers/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_cover_source_error_is_a_problem(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    cid = register(conn, "https://fake.test/covers/other.png")
    fake_of(app).fail_next("fetch_cover", SourceError("unavailable", "down"))
    r = client.get(f"/api/covers/{cid}")
    assert r.status_code == 503 and r.json()["code"] == "SOURCE_UNAVAILABLE"
    assert catalog_read.cover_id_for("fake", "https://fake.test/covers/other.png") == cid


def test_cover_requires_a_profile(client: TestClient) -> None:
    assert client.get("/api/covers/x").status_code in (401, 409)


def test_slow_cover_answers_202_and_arrives_on_the_next_request(
    client: TestClient,
    app: FastAPI,
    conn: Any,
    member: ProfileRow,
    as_profile: AsProfile,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A slow site never holds one of the browser's six connections (ARCHITECTURE 8.4a)."""
    as_profile(client, member)
    cid = register(conn)
    fake = fake_of(app)
    go = threading.Event()
    real = fake.fetch_cover
    asked: list[str] = []

    def slow(url: str, **kw: Any) -> Any:
        asked.append(url)
        assert go.wait(10)
        return real(url, **kw)

    monkeypatch.setattr(fake, "fetch_cover", slow)
    monkeypatch.setattr(defaults, "COVER_WAIT_S", 0.02)
    for _ in range(3):
        r = client.get(f"/api/covers/{cid}")
        assert r.status_code == 202 and r.content == b""
        assert r.headers["cache-control"] == "no-store" and r.headers["retry-after"] == "1"
    go.set()
    recorded(conn, cid)
    r = client.get(f"/api/covers/{cid}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert len(asked) == 1  # one fetch however often the browser asked


def test_a_search_fetches_its_covers_before_the_browser_asks(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    items = client.get("/api/sources/fake/search", params={"q": "fake"}).json()["items"]
    cid = next(i["cover_id"] for i in items if i["cover_id"])
    recorded(conn, cid)
    assert client.get(f"/api/covers/{cid}").headers["x-oneshelf-cache"] == "ram"
