from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.library import catalog_read
from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.base import SourceError
from tests.integration._catalog_helpers import count, fake_of

AsProfile = Callable[..., str]


def resolve(c: TestClient, key: str = "fake-manga", lang: str | None = None) -> Any:
    body: dict[str, Any] = {"source_id": "fake", "source_key": key}
    if lang:
        body["language"] = lang
    return c.post("/api/works/resolve", json=body)


def test_resolve_is_idempotent(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    a = resolve(client)
    assert a.status_code == 201 and a.json()["created"] is True
    b = resolve(client)
    assert b.status_code == 200 and b.json()["created"] is False
    assert a.json()["work_id"] == b.json()["work_id"] and a.json()["track_id"] == b.json()["track_id"]
    assert count(conn, "works") == 1 and count(conn, "tracks") == 1
    t = catalog_read.get_track(conn, a.json()["track_id"])
    assert t is not None and t.language == "ar"  # meta.languages[0]


def test_second_language_same_work_new_track(
    client: TestClient, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    a = resolve(client, lang="ar").json()
    b = resolve(client, lang="en")
    assert b.status_code == 201
    assert b.json()["work_id"] == a["work_id"] and b.json()["track_id"] != a["track_id"]
    assert resolve(client, lang="en").json()["created"] is False


def test_language_unavailable(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    r = resolve(client, lang="de")
    assert r.status_code == 422 and r.json()["code"] == "LANGUAGE_UNAVAILABLE"
    assert count(conn, "works") == 0


def test_resolve_unknown_source_and_key(
    client: TestClient, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    assert client.post("/api/works/resolve", json={"source_id": "nope", "source_key": "x"}).status_code == 404
    assert resolve(client, "does-not-exist").status_code == 404


def test_work_detail_languages_and_add_track(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    r = resolve(client, lang="ar").json()
    wd = client.get(f"/api/works/{r['work_id']}")
    assert wd.status_code == 200
    d = wd.json()
    assert d["title"] == "Fake Manga" and d["content_rating"] == "safe" and d["content_type"] == "manga"
    assert d["cover_id"] and [t["language"] for t in d["tracks"]] == ["ar"]
    assert d["tracks"][0]["reading_direction"] == "rtl" and d["tracks"][0]["catalog"]["unit_count"] == 0

    fake = fake_of(app)
    langs = client.get(f"/api/works/{r['work_id']}/languages").json()["items"]
    assert langs == [{"source_id": "fake", "source_key": "fake-manga", "languages": ["ar", "en"]}]
    n = len([c for c in fake.calls if c[0] == "get_work"])
    client.get(f"/api/works/{r['work_id']}/languages")
    assert len([c for c in fake.calls if c[0] == "get_work"]) == n  # memo (WORK_LANGUAGES_TTL_S)

    t = client.post(f"/api/works/{r['work_id']}/tracks", json={"source_id": "fake", "language": "en"})
    assert t.status_code == 201 and t.json()["language"] == "en"
    again = client.post(f"/api/works/{r['work_id']}/tracks", json={"source_id": "fake", "language": "en"})
    assert again.status_code == 200 and again.json()["id"] == t.json()["id"]
    bad = client.post(f"/api/works/{r['work_id']}/tracks", json={"source_id": "fake", "language": "de"})
    assert bad.status_code == 422 and bad.json()["code"] == "LANGUAGE_UNAVAILABLE"
    assert client.get("/api/works/nope").status_code == 404
    assert (
        client.post("/api/works/nope/tracks", json={"source_id": "fake", "language": "en"}).status_code == 404
    )


def test_units_refresh_and_failure_returns_stored(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    r = resolve(client, lang="en").json()
    u = client.get(f"/api/tracks/{r['track_id']}/units")
    assert u.status_code == 200
    body = u.json()
    assert [x["number"] for x in body["units"]] == ["1", "2", "2", "3", "4"]
    assert (
        body["catalog"]["complete"] is True
        and body["catalog"]["fetched_at"]
        and body["refresh_error"] is None
    )
    ext = [x for x in body["units"] if x["availability"] == "external"]
    assert len(ext) == 1 and ext[0]["external_url"]
    assert any(x["groups"] == ["Group B"] for x in body["units"])

    fake = fake_of(app)
    n = len([c for c in fake.calls if c[0] == "list_units"])
    client.get(f"/api/tracks/{r['track_id']}/units")  # fresh: no refresh
    assert len([c for c in fake.calls if c[0] == "list_units"]) == n

    old = clock.to_iso(clock.now().replace(year=2020))
    conn.execute("UPDATE tracks SET catalog_fetched_at = ? WHERE id = ?", (old, r["track_id"]))
    fake.fail_next("list_units", SourceError("rate_limited", "slow down", retry_after=12))
    stale = client.get(f"/api/tracks/{r['track_id']}/units")
    assert stale.status_code == 200  # progressive source: stored units answer at once, the refresh runs on
    sb = _wait_idle(client, r["track_id"])
    assert len(sb["units"]) == 5
    assert sb["refresh_error"] == {"code": "SOURCE_RATE_LIMITED", "retry_after": 12.0}

    forced = client.post(f"/api/tracks/{r['track_id']}/refresh")  # E27: force, ignores the failure backoff
    assert forced.status_code == 200 and forced.json()["refresh_error"] is None
    assert len(forced.json()["units"]) == 5
    assert client.get("/api/tracks/nope/units").status_code == 404
    assert client.post("/api/tracks/nope/refresh").status_code == 404


def test_first_fetch_failure_is_the_error(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    r = resolve(client, lang="en").json()
    fake_of(app).fail_next("list_units", SourceError("unavailable", "down"))
    u = client.get(f"/api/tracks/{r['track_id']}/units")
    assert u.status_code == 503 and u.json()["code"] == "SOURCE_UNAVAILABLE"


def test_apply_incomplete_never_marks_missing_via_api(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    r = resolve(client, "fake-long", lang="ar").json()
    fake = fake_of(app)
    client.get(f"/api/tracks/{r['track_id']}/units")
    _wait_idle(client, r["track_id"])
    fake.fail_catalog_after(1)
    client.post(f"/api/tracks/{r['track_id']}/refresh")
    _wait_idle(client, r["track_id"])
    rows = catalog_read.list_units(conn, r["track_id"])
    assert len(rows) == 120 and all(x.missing_since is None for x in rows)


def _wait_idle(c: TestClient, track_id: str, timeout: float = 10.0) -> dict[str, Any]:
    end = time.monotonic() + timeout
    while True:
        body: dict[str, Any] = c.get(f"/api/tracks/{track_id}/units").json()
        if not body["catalog"]["refreshing"] or time.monotonic() > end:
            return body
        time.sleep(0.05)


def test_an_added_track_brings_its_own_cover(
    client: TestClient,
    app: FastAPI,
    member: ProfileRow,
    as_profile: AsProfile,
    conn: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    as_profile(client, member)
    r = resolve(client, lang="ar").json()
    fake = fake_of(app)
    real = fake.get_work
    monkeypatch.setattr(
        fake,
        "get_work",
        lambda key, **kw: replace(real(key, **kw), cover_url="https://fake.test/covers/en.png"),
    )
    before = count(conn, "covers")
    t = client.post(f"/api/works/{r['work_id']}/tracks", json={"source_id": "fake", "language": "en"})
    assert t.status_code == 201
    assert count(conn, "covers") == before + 1  # without the row its picture is a 404
