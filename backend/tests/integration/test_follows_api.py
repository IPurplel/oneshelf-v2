"""E60-E64 and E69 over HTTP (P4-2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.files.household_repo import FilesSettings, put_files_settings
from oneshelf.follows.types import NullReleaseSink
from oneshelf.profiles.models import ProfileRow
from tests import factories
from tests.fakes.follows import RecordingPublisher, RecordingReleaseSink


@pytest.fixture
def pub(app: FastAPI, client: TestClient) -> RecordingPublisher:
    p = RecordingPublisher()
    app.state.events = p
    return p


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> TestClient:
    as_profile(client, member)
    return client


def seed(conn: Any, rating: str | None = None) -> Any:
    w = factories.make_work(conn, content_rating=rating)
    t = factories.make_track(conn, w.id)
    conn.execute("UPDATE tracks SET catalog_fetched_at = ? WHERE id = ?", (clock.now_iso(), t.id))
    return w, t


def test_happy_paths(me: TestClient, conn: Any, pub: RecordingPublisher) -> None:
    w, t = seed(conn)
    assert me.get("/api/follows").json() == {"items": []}
    r = me.put(f"/api/follows/{t.id}", json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["track_id"] == t.id and body["work_title"] == w.title
    assert body["notify"] is True and body["download_new"] is False  # INV-9: off unless asked
    assert body["download_allowed"] is True  # phase 3 wired: the household allows downloads of "fake"
    assert [i["track_id"] for i in me.get("/api/follows").json()["items"]] == [t.id]
    wf = me.get(f"/api/works/{w.id}/follows").json()
    assert wf["tracks"][0]["followable"] is True and wf["tracks"][0]["following"]["track_id"] == t.id
    chk = me.post(f"/api/follows/{t.id}/check")
    assert chk.status_code == 200 and isinstance(chk.json()["queued"], bool)  # scheduler wired by P4-4
    rm = me.delete(f"/api/follows/{t.id}")
    assert rm.status_code == 200 and rm.json()["track_id"] == t.id and rm.json()["undo_until"]
    assert me.get("/api/follows").json() == {"items": []}
    assert me.post(f"/api/follows/{t.id}/restore").status_code == 200
    assert len(me.get("/api/follows").json()["items"]) == 1


def test_download_new_with_null_sink_is_422(me: TestClient, app: FastAPI, conn: Any) -> None:
    app.state.release_sink = NullReleaseSink()  # no download engine
    _, t = seed(conn)
    r = me.put(f"/api/follows/{t.id}", json={"download_new": True})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"


def test_download_new_allowed_with_sink(me: TestClient, app: FastAPI, conn: Any) -> None:
    app.state.release_sink = RecordingReleaseSink(allowed=["fake"])
    _, t = seed(conn)
    r = me.put(f"/api/follows/{t.id}", json={"download_new": True})
    assert r.status_code == 200 and r.json()["download_new"] is True and r.json()["download_allowed"] is True


def test_download_new_is_422_when_the_owner_turned_the_source_off(me: TestClient, conn: Any) -> None:
    put_files_settings(conn, FilesSettings(source_downloads={"fake": False}))
    _, t = seed(conn)
    r = me.put(f"/api/follows/{t.id}", json={"download_new": True})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    ok = me.put(f"/api/follows/{t.id}", json={})
    assert ok.status_code == 200 and ok.json()["download_allowed"] is False


def test_download_new_is_accepted_through_the_download_sink(me: TestClient, conn: Any) -> None:
    _, t = seed(conn)
    r = me.put(f"/api/follows/{t.id}", json={"download_new": True})
    assert r.status_code == 200, r.text
    assert r.json()["download_new"] is True and r.json()["download_allowed"] is True


def test_strict_body(me: TestClient, conn: Any) -> None:
    _, t = seed(conn)
    assert me.put(f"/api/follows/{t.id}", json={"nope": 1}).status_code == 422


def test_other_profiles_follow_is_404(
    client: TestClient, conn: Any, member: ProfileRow, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    _, t = seed(conn)
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    assert client.put(f"/api/follows/{t.id}", json={}).status_code == 200
    as_profile(client, member)
    assert client.get("/api/follows").json() == {"items": []}  # a member cannot see the owner's follows
    assert client.delete(f"/api/follows/{t.id}").status_code == 404
    assert client.post(f"/api/follows/{t.id}/restore").status_code == 404
    assert client.post(f"/api/follows/{t.id}/check").status_code == 404


def test_filtered_work_is_404_on_follow_and_absent_from_list(
    me: TestClient, conn: Any, member: ProfileRow
) -> None:
    w, t = seed(conn)
    conn.execute("UPDATE works SET content_rating = 'erotica' WHERE id = ?", (w.id,))
    # the fake source rates by 'mangadex' scheme; the member default filter hides erotica
    assert me.put(f"/api/follows/{t.id}", json={}).status_code == 404
    assert me.get(f"/api/works/{w.id}/follows").status_code == 404


def test_filter_tightening_hides_an_existing_follow(me: TestClient, conn: Any) -> None:
    w, t = seed(conn)
    assert me.put(f"/api/follows/{t.id}", json={}).status_code == 200
    conn.execute("UPDATE works SET content_rating = 'erotica' WHERE id = ?", (w.id,))
    assert me.get("/api/follows").json() == {"items": []}
    conn.execute("UPDATE works SET content_rating = 'safe' WHERE id = ?", (w.id,))
    assert len(me.get("/api/follows").json()["items"]) == 1  # the row stayed


def test_hidden_source_is_absent_and_refused(me: TestClient, conn: Any, member: ProfileRow) -> None:
    w, t = seed(conn)
    assert me.put(f"/api/follows/{t.id}", json={}).status_code == 200
    conn.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (member.id, "hidden_sources", '{"source_ids": ["fake"]}', clock.now_iso()),
    )
    assert me.get("/api/follows").json() == {"items": []}
    assert me.put(f"/api/follows/{t.id}", json={}).status_code == 404
    assert me.get(f"/api/works/{w.id}/follows").status_code == 404


def test_follow_event_published_once_per_write(
    me: TestClient, conn: Any, member: ProfileRow, pub: RecordingPublisher
) -> None:
    _, t = seed(conn)
    me.put(f"/api/follows/{t.id}", json={})
    assert [(p, e.type) for p, e in pub.events] == [(member.id, "follow")]
    me.delete(f"/api/follows/{t.id}")
    me.post(f"/api/follows/{t.id}/restore")
    assert len(pub.events) == 3
    me.get("/api/follows")
    assert len(pub.events) == 3  # reads publish nothing


def test_reads_issue_no_writes(me: TestClient, conn: Any, app: FastAPI) -> None:
    w, t = seed(conn)
    me.put(f"/api/follows/{t.id}", json={})
    statements: list[str] = []
    from oneshelf.db import connection as dbconn

    real = dbconn.connect

    def traced(*a: Any, **k: Any) -> Any:
        c = real(*a, **k)
        c.set_trace_callback(statements.append)
        return c

    from unittest.mock import patch

    with patch.object(dbconn, "connect", traced):
        assert me.get("/api/follows").status_code == 200
        assert me.get(f"/api/works/{w.id}/follows").status_code == 200
    writes = [
        s
        for s in statements
        if s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "BEGIN", "COMMIT"))
    ]
    assert writes == []
    assert statements, "trace saw no statements"


def test_unauthenticated_is_401(client: TestClient) -> None:
    assert client.get("/api/follows").status_code in (401, 409)


def test_a_corrected_title_shows_in_the_follow_lists(
    me: TestClient, conn: Any, pub: RecordingPublisher
) -> None:
    w, t = seed(conn)
    assert me.put(f"/api/follows/{t.id}", json={}).status_code == 200
    assert me.put(f"/api/works/{w.id}/correction", json={"title": "My title"}).status_code == 200
    assert me.get("/api/follows").json()["items"][0]["work_title"] == "My title"
    assert me.get(f"/api/works/{w.id}/follows").json()["tracks"][0]["following"]["work_title"] == "My title"
    assert me.put(f"/api/follows/{t.id}", json={}).json()["work_title"] == "My title"
