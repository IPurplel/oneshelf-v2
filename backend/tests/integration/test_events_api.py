"""E68 GET /api/events (P4-6). Streams are bounded: every test ends its stream by closing the bus or by limit."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.events.bus import EventBus
from oneshelf.events.types import Event
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults


def read_until(lines: Any, pred: Callable[[list[str]], bool]) -> list[str]:
    got: list[str] = []
    for line in lines:
        got.append(line)
        if pred(got):
            break
    return got


def test_no_session_is_401(client: TestClient, member: ProfileRow) -> None:
    r = client.get("/api/events")
    assert r.status_code == 401


def test_frames_and_retry(app: FastAPI, client: TestClient, member: ProfileRow, as_profile: Any) -> None:
    as_profile(client, member)
    with client.stream("GET", "/api/events") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["x-accel-buffering"] == "no"
        app.state.events.publish(member.id, Event("notification", {"unread": 3}))
        lines = read_until(r.iter_lines(), lambda g: any(x.startswith("data:") for x in g))
    assert lines[0] == f"retry: {defaults.EVENTS_RETRY_MS}"
    assert lines[1].startswith("id: ") and lines[1][4:].isdigit()  # see test_a_restart_is_noticed
    assert sum(x.startswith("id: ") and x[4:].isdigit() for x in lines) == 2
    assert "event: notification" in lines
    data = json.loads(next(x for x in lines if x.startswith("data:"))[5:])
    assert data == {"type": "notification", "unread": 3}


def test_last_event_id_replays(app: FastAPI, client: TestClient, member: ProfileRow, as_profile: Any) -> None:
    as_profile(client, member)
    for n in (1, 2, 3):
        app.state.events.publish(member.id, Event("notification", {"unread": n}))
    first = app.state.events._rings[member.id][0].id  # noqa: SLF001
    with client.stream("GET", "/api/events", headers={"Last-Event-ID": str(first)}) as r:
        lines = read_until(r.iter_lines(), lambda g: sum(x.startswith("data:") for x in g) == 2)
    assert [x for x in lines if x.startswith("id:")] == [f"id: {first + 1}", f"id: {first + 2}"]


def test_member_never_receives_owner_events(
    app: FastAPI, client: TestClient, member: ProfileRow, owner: ProfileRow, as_profile: Any
) -> None:
    as_profile(client, member)
    with client.stream("GET", "/api/events") as r:
        app.state.events.publish(owner.id, Event("notification", {"unread": 9}))
        app.state.events.publish(member.id, Event("follow", {"track_id": "t1"}))
        lines = read_until(r.iter_lines(), lambda g: any(x.startswith("data:") for x in g))
    data = [x for x in lines if x.startswith("data:")]
    assert len(data) == 1 and '"follow"' in data[0] and "9" not in data[0]


def test_heartbeat(
    app: FastAPI, client: TestClient, member: ProfileRow, as_profile: Any, monkeypatch: Any
) -> None:
    monkeypatch.setattr(defaults, "EVENTS_HEARTBEAT_S", 0.05)
    as_profile(client, member)
    with client.stream("GET", "/api/events") as r:
        lines = read_until(r.iter_lines(), lambda g: ": hb" in g)
    assert ": hb" in lines


def test_stream_ends_when_session_is_gone(
    app: FastAPI, client: TestClient, member: ProfileRow, as_profile: Any, conn: Any, monkeypatch: Any
) -> None:
    monkeypatch.setattr(defaults, "EVENTS_HEARTBEAT_S", 0.05)
    token = as_profile(client, member)
    with client.stream("GET", "/api/events") as r:
        conn.execute("DELETE FROM sessions")
        conn.commit()
        lines = list(r.iter_lines())  # must terminate by itself
    assert lines[0].startswith("retry:")
    del token


def test_bus_close_ends_stream(app: FastAPI, client: TestClient, member: ProfileRow, as_profile: Any) -> None:
    as_profile(client, member)
    with client.stream("GET", "/api/events") as r:
        threading.Timer(0.1, app.state.events.close).start()
        lines = list(r.iter_lines())
    assert [x for x in lines if x and not x.startswith("id:")] == [f"retry: {defaults.EVENTS_RETRY_MS}"]


def test_a_restart_is_noticed_by_a_tab_that_never_got_an_event(
    app: FastAPI, client: TestClient, member: ProfileRow, as_profile: Any
) -> None:
    # the browser returns with the last id it saw; without one it is taken for a new tab and gets no resync
    as_profile(client, member)
    with client.stream("GET", "/api/events") as r:
        lines = read_until(r.iter_lines(), lambda g: "" in g)
    seen = next(x[4:] for x in lines if x.startswith("id: "))
    app.state.events.close()
    app.state.events = EventBus(int(seen) + 60_000)  # the next process, a minute later
    with client.stream("GET", "/api/events", headers={"Last-Event-ID": seen}) as r:
        lines = read_until(r.iter_lines(), lambda g: any(x.startswith("data:") for x in g))
    assert "event: resync" in lines


def test_stream_performs_no_db_writes(
    app: FastAPI,
    client: TestClient,
    member: ProfileRow,
    as_profile: Any,
    config: Any,
    conn: Any,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(defaults, "EVENTS_HEARTBEAT_S", 0.05)
    as_profile(client, member)
    before = conn.execute("PRAGMA data_version").fetchone()[0]
    app.state.sessions.flush()
    before = conn.execute("PRAGMA data_version").fetchone()[0]
    with client.stream("GET", "/api/events") as r:
        read_until(r.iter_lines(), lambda g: g.count(": hb") >= 3)
    other = sqlite3.connect(config.db_path)
    # data_version of *our* connection changes only when another connection committed
    assert conn.execute("PRAGMA data_version").fetchone()[0] == before
    other.close()
