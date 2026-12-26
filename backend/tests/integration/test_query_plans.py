"""The queries behind the screens stay cheap on a large library (ARCHITECTURE goal 6; the server has HDDs).

No timing here: these look at SQLite's plan and at how many statements a request runs. A plan that searches
``reading_state`` by ``profile_id`` alone once per work, or a request whose statements grow with its rows, is what
made the screens slow on a library of a few hundred works."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.db import connection
from oneshelf.follows import download_sink
from oneshelf.profiles.models import ProfileRow
from tests import factories

NOW = "2026-01-01T00:00:00.000000Z"


class Trace:
    def __init__(self) -> None:
        self.sql: list[str] = []
        self.connections = 0
        self.on = False


@pytest.fixture
def trace(monkeypatch: pytest.MonkeyPatch) -> Iterator[Trace]:
    seen = Trace()
    real = connection.connect

    def traced(path: Any) -> Any:
        conn = real(path)
        if seen.on:
            seen.connections += 1

        def note(sql: str) -> None:
            if seen.on and not sql.lstrip().upper().startswith(("PRAGMA", "--")):
                seen.sql.append(sql)

        conn.set_trace_callback(note)
        return conn

    monkeypatch.setattr(connection, "connect", traced)
    monkeypatch.setattr(download_sink, "connect", traced)
    yield seen


def get(client: TestClient, trace: Trace, url: str) -> tuple[Any, list[str]]:
    client.get(url)  # warm the session memo
    trace.sql, trace.connections, trace.on = [], 0, True
    r = client.get(url)
    trace.on = False
    assert r.status_code == 200, r.text
    return r.json(), list(trace.sql)


def plan(conn: Any, sql: str) -> list[str]:
    return [str(row[3]) for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]


def read(
    conn: Any, profile: ProfileRow, unit_id: str, work_id: str, state: str = "read", at: str = NOW
) -> None:
    conn.execute(
        "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at) VALUES (?,?,?,?,1,?)",
        (profile.id, unit_id, work_id, state, at),
    )


def library(conn: Any, profile: ProfileRow, n: int) -> list[tuple[str, str, list[str]]]:
    """``n`` shelved, followed works with a release, a finished download and a history session each."""
    out = []
    for i in range(n):
        work = factories.make_work(conn)
        track = factories.make_track(conn, work.id, cover_url=f"https://fake.test/{new_id()}.jpg")
        units = [u.id for u in factories.make_units(conn, track.id, 3)]
        conn.execute(
            "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
            (profile.id, work.id, NOW, NOW),
        )
        read(conn, profile, units[0], work.id)
        conn.execute(
            "INSERT INTO follows(profile_id, track_id, work_id, created_at, updated_at) VALUES (?,?,?,?,?)",
            (profile.id, track.id, work.id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO notifications(profile_id, id, kind, dedupe_key, work_id, track_id, unit_ids_json,"
            " unit_count, created_at) VALUES (?,?,'release',?,?,?,?,3,?)",
            (
                profile.id,
                new_id(),
                new_id(),
                work.id,
                track.id,
                f'["{units[0]}","{units[1]}","{units[2]}"]',
                NOW,
            ),
        )
        conn.execute(
            "INSERT INTO file_jobs(id, kind, unit_id, requested_by, state, created_at, updated_at)"
            " VALUES (?,'download',?,?,'failed',?,?)",
            (new_id(), units[i % 3], profile.id, NOW, NOW),
        )
        conn.execute(
            "INSERT INTO reading_history(profile_id, id, unit_id, work_id, started_at, ended_at, active_s)"
            " VALUES (?,?,?,?,?,?,60)",
            (profile.id, new_id(), units[0], work.id, clock.now_iso(), clock.now_iso()),
        )
        out.append((work.id, track.id, units))
    return out


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> ProfileRow:
    as_profile(client, member)
    return member


# ---- progress is looked up per work, not by reading the whole profile for every work -------------------------------
def test_screens_with_progress_counts_never_scan_the_profile_per_work(
    client: TestClient, conn: Any, me: ProfileRow, trace: Trace
) -> None:
    works = library(conn, me, 3)
    created = client.post("/api/collections", json={"name": "C", "op_id": new_id()}).json()
    client.put(f"/api/collections/{created['id']}/items/{works[0][0]}")
    shelf = client.post(
        "/api/smart-shelves", json={"name": "S", "op_id": new_id(), "query": {"sort": "progress"}}
    )
    assert shelf.status_code == 201, shelf.text
    for url in (
        "/api/shelf",
        "/api/shelf?view=reading",
        f"/api/collections/{created['id']}",
        f"/api/smart-shelves/{shelf.json()['id']}/items",
    ):
        body, sql = get(client, trace, url)
        assert body["items"], url
        details = [line for s in sql if "reading_state" in s for line in plan(conn, s)]
        assert not [d for d in details if d.startswith("SEARCH rs ") and "work_id=?" not in d], url
        counted = [i["progress"]["read_units"] for i in body["items"] if "progress" in i]
        assert counted == [1] * len(counted), url


def test_continue_takes_the_latest_opened_unit_of_each_work(
    client: TestClient, conn: Any, me: ProfileRow, trace: Trace
) -> None:
    a, b, c = (factories.make_work(conn) for _ in range(3))
    units = {w.id: factories.make_units(conn, factories.make_track(conn, w.id).id, 4) for w in (a, b, c)}
    read(conn, me, units[a.id][1].id, a.id, "partial", "2026-01-03T00:00:00.000000Z")
    read(conn, me, units[a.id][0].id, a.id, "partial", "2026-01-01T00:00:00.000000Z")
    read(conn, me, units[a.id][2].id, a.id, "unread", "2026-01-09T00:00:00.000000Z")  # not reading activity
    tied = sorted(u.id for u in units[b.id][:2])  # the same instant: the lowest unit id wins
    for uid in tied:
        read(conn, me, uid, b.id, "partial", "2026-01-02T00:00:00.000000Z")
    read(conn, me, units[c.id][0].id, c.id, "unread")
    body, sql = get(client, trace, "/api/progress/continue")
    assert [(i["work"]["id"], i["unit"]["id"]) for i in body["items"]] == [
        (a.id, units[a.id][1].id),
        (b.id, tied[0]),
    ]
    details = [line for s in sql if "reading_state" in s for line in plan(conn, s)]
    assert not [d for d in details if d.startswith("SCAN rs") or d.startswith("SCAN reading_state")]


def test_monitor_finds_each_last_read_without_scanning_progress(conn: Any, me: ProfileRow) -> None:
    from oneshelf.files import limits_repo

    works = library(conn, me, 2)
    read(conn, me, works[0][2][1], works[0][0], at="2026-05-01T00:00:00.000000Z")
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    assert limits_repo.last_progress(conn) == {me.id: "2026-05-01T00:00:00.000000Z"}
    conn.set_trace_callback(None)
    assert not [d for d in plan(conn, seen[0]) if d.startswith("SCAN r ")]


# ---- statements do not grow with the number of rows ---------------------------------------------------------------
@pytest.mark.parametrize(
    "url",
    ["/api/follows", "/api/files/jobs?scope=finished", "/api/history/stats?range=all", "/api/history"],
)
def test_statements_do_not_grow_with_rows(
    client: TestClient, conn: Any, me: ProfileRow, trace: Trace, url: str
) -> None:
    library(conn, me, 2)
    _, few = get(client, trace, url)
    few_connections = trace.connections
    library(conn, me, 5)
    _, many = get(client, trace, url)
    assert len(many) == len(few), many
    assert trace.connections == few_connections


def test_follows_count_new_units_per_track(client: TestClient, conn: Any, me: ProfileRow) -> None:
    works = library(conn, me, 2)  # each: three released units, the first one already opened
    items = client.get("/api/follows").json()["items"]
    assert {i["track_id"]: i["new_units"] for i in items} == {t: 2 for _, t, _ in works}
    conn.execute("UPDATE notifications SET read_at = ? WHERE track_id = ?", (NOW, works[0][1]))
    items = client.get("/api/follows").json()["items"]
    assert {i["track_id"]: i["new_units"] for i in items} == {works[0][1]: 0, works[1][1]: 2}
