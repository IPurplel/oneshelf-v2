"""E93-E95 over HTTP (P5-4): merged reads, clears that delete nothing else (INV-23), the setting, stats."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.history import history_repo
from oneshelf.history.recorder import Recorder
from oneshelf.history.types import HistorySession, ProgressNote
from oneshelf.profiles.models import ProfileRow
from tests import factories
from tests.integration.organise.conftest import Library

D1 = "2026-12-20T10:00:00.000Z"
D0 = "2026-12-19T10:00:00.000Z"


@pytest.fixture
def rec(app: FastAPI, client: TestClient, config: Any) -> Recorder:
    r = Recorder(config.db_path)
    old = app.state.history
    app.state.history = r
    yield r  # type: ignore[misc]
    app.state.history = old
    r.close()


def _first_unit(conn: Any, work_id: str) -> str:
    row = conn.execute(
        "SELECT u.id FROM units u JOIN tracks t ON t.id = u.track_id WHERE t.work_id = ? ORDER BY u.id",
        (work_id,),
    ).fetchone()
    return str(row["id"])


def stored(
    conn: Any,
    pid: str,
    sid: str,
    lib: Library,
    started: str,
    *,
    unit: int = 0,
    work: Any = None,
    active: int = 60,
    done: bool = False,
) -> HistorySession:
    w = work or lib.work
    uid = lib.units[unit].id if work is None else _first_unit(conn, w.id)
    s = HistorySession(sid, pid, uid, w.id, started, started, active, 0.0, 0.5, done)
    history_repo.upsert_sessions(conn, [s])
    conn.commit()
    return s


def count(conn: Any, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608


def test_pending_sessions_appear_without_a_flush(
    rec: Recorder, conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    rec.note(ProgressNote(alice.id, library.units[0].id, library.work.id, "partial", 0.1, D1))
    rec.note(
        ProgressNote(alice.id, library.units[0].id, library.work.id, "read", 1.0, "2026-12-20T10:01:00.000Z")
    )
    before = conn.total_changes
    body = c.get("/api/history").json()
    assert [(e["work"]["id"], e["active_seconds"], e["completed"]) for e in body["items"]] == [
        (library.work.id, 60, True)
    ]
    assert body["items"][0]["unit"]["id"] == library.units[0].id
    assert conn.total_changes == before
    assert count(conn, "reading_history") == 0  # a read never writes (P-7)
    rec.flush()
    again = c.get("/api/history").json()["items"]
    assert [e["id"] for e in again] == [
        e["id"] for e in body["items"]
    ]  # same id, no duplicate after the flush


def test_history_page_keyset_is_stable(
    conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    for i, t in enumerate([D0, D1, D1, "2026-12-18T10:00:00.000Z", "2026-12-17T10:00:00.000Z"]):
        stored(conn, alice.id, f"s{i}", library, t)
    first = c.get("/api/history", params={"limit": 2}).json()
    assert [e["id"] for e in first["items"]] == ["s1", "s2"] and first["next_before"]
    stored(conn, alice.id, "newest", library, "2026-12-21T10:00:00.000Z")  # arrives between the two requests
    second = c.get("/api/history", params={"limit": 2, "before": first["next_before"]}).json()
    assert [e["id"] for e in second["items"]] == ["s0", "s3"]
    third = c.get("/api/history", params={"limit": 2, "before": second["next_before"]}).json()
    assert [e["id"] for e in third["items"]] == ["s4"] and third["next_before"] is None
    assert c.get("/api/history", params={"before": "!!"}).status_code == 422
    assert c.get("/api/history", params={"limit": 101}).status_code == 422


def test_delete_one_work_keeps_the_rest(
    rec: Recorder, conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    stored(conn, alice.id, "a", library, D1)
    stored(conn, alice.id, "b", library, D0, work=library.other)
    rec.note(ProgressNote(alice.id, library.units[1].id, library.work.id, "read", 1.0, D1))
    assert c.delete("/api/history", params={"work_id": library.work.id}).status_code == 204
    assert [e["id"] for e in c.get("/api/history").json()["items"]] == ["b"]
    assert rec.snapshot(alice.id) == []
    assert c.delete("/api/history/b").status_code == 204
    assert c.delete("/api/history/b").status_code == 404
    assert c.get("/api/history").json()["items"] == []
    assert c.delete("/api/history", params={"work_id": library.hidden.id}).status_code == 404


def test_clearing_history_keeps_progress_and_everything_else(
    rec: Recorder,
    conn: Any,
    alice: ProfileRow,
    bob: ProfileRow,
    library: Library,
    as_alice: Callable[[], TestClient],
) -> None:
    c = as_alice()
    assert c.put(f"/api/shelf/{library.work.id}", json={"favorite": True}).status_code in (200, 201)
    assert c.post(f"/api/progress/units/{library.units[0].id}/read", json={"read": True}).status_code == 200
    stored(conn, alice.id, "a", library, D1)
    stored(conn, bob.id, "b", library, D1)
    rec.note(ProgressNote(alice.id, library.units[1].id, library.work.id, "read", 1.0, D1))
    tables = ("reading_state", "shelf_entries", "profile_settings", "works", "units", "profiles")
    before = {t: count(conn, t) for t in tables}
    assert c.delete("/api/history").status_code == 204
    assert {t: count(conn, t) for t in tables} == before
    assert c.get("/api/history").json()["items"] == []
    assert c.get("/api/shelf").json()["items"][0]["work"]["id"] == library.work.id
    assert c.get(f"/api/progress/units/{library.units[0].id}").json()["state"] == "read"
    assert count(conn, "reading_history") == 1  # Bob's row is untouched


def test_pausing_history_drops_pending_and_records_nothing(
    rec: Recorder, conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    assert c.get("/api/history/settings").json() == {"enabled": True}
    rec.note(ProgressNote(alice.id, library.units[0].id, library.work.id, "read", 1.0, D1))
    stored(conn, alice.id, "old", library, D0)
    assert c.put("/api/history/settings", json={"enabled": False}).json() == {"enabled": False}
    assert rec.snapshot(alice.id) == []
    rec.note(ProgressNote(alice.id, library.units[1].id, library.work.id, "read", 1.0, D1))
    rec.flush()
    assert [r["id"] for r in conn.execute("SELECT id FROM reading_history").fetchall()] == ["old"]
    assert [e["id"] for e in c.get("/api/history").json()["items"]] == [
        "old"
    ]  # stored rows stay until cleared
    assert c.put("/api/history/settings", json={"enabled": "maybe"}).status_code == 422
    assert c.put("/api/history/settings", json={"enabled": True}).json() == {"enabled": True}


def test_history_of_another_profile_is_404(
    conn: Any,
    alice: ProfileRow,
    bob: ProfileRow,
    library: Library,
    as_alice: Callable[[], TestClient],
    as_bob: Callable[[], TestClient],
) -> None:
    stored(conn, bob.id, "bobs", library, D1)
    c = as_alice()
    assert c.get("/api/history").json()["items"] == []
    assert c.delete("/api/history/bobs").status_code == 404
    assert count(conn, "reading_history") == 1
    assert as_bob().get("/api/history").json()["items"][0]["id"] == "bobs"


def test_history_leaves_out_works_the_profile_may_not_see(
    conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    track = conn.execute("SELECT id FROM tracks WHERE work_id = ?", (library.filtered.id,)).fetchone()
    factories.make_units(conn, track["id"], 1)
    conn.commit()
    stored(conn, alice.id, "ok", library, D1)
    stored(conn, alice.id, "hid", library, D1, work=library.hidden)
    stored(conn, alice.id, "flt", library, D1, work=library.filtered)
    c = as_alice()
    assert [e["id"] for e in c.get("/api/history").json()["items"]] == ["ok"]
    assert c.get("/api/history/stats").json()["sessions"] == 1


def test_history_shows_the_corrected_title(
    app: FastAPI, conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    stored(conn, alice.id, "a", library, D1)
    conn.execute(
        "INSERT INTO work_corrections(profile_id, work_id, title, title_key, updated_at) VALUES (?,?,?,?,?)",
        (alice.id, library.work.id, "عنوان مصحح", "عنوان مصحح", D1),
    )
    conn.commit()
    app.state.corrections.invalidate(alice.id)
    c = as_alice()
    assert c.get("/api/history").json()["items"][0]["work"]["title"] == "عنوان مصحح"
    assert c.get("/api/history/stats").json()["top_works"][0]["work"]["title"] == "عنوان مصحح"


def test_stats_endpoint_counts_days_in_the_requested_zone(
    monkeypatch: pytest.MonkeyPatch,
    conn: Any,
    alice: ProfileRow,
    library: Library,
    as_alice: Callable[[], TestClient],
) -> None:
    from datetime import UTC, datetime

    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 20, 12, 0, tzinfo=UTC))
    stored(conn, alice.id, "a", library, "2026-12-19T23:30:00.000Z")
    stored(conn, alice.id, "b", library, "2026-12-20T01:00:00.000Z", unit=1, done=True)
    c = as_alice()
    utc = c.get("/api/history/stats", params={"range": "7d"}).json()
    riyadh = c.get("/api/history/stats", params={"range": "7d", "tz": "Asia/Riyadh"}).json()
    assert (utc["tz"], utc["days_read"], utc["current_streak_days"]) == ("UTC", 2, 2)
    assert (riyadh["tz"], riyadh["days_read"], riyadh["current_streak_days"]) == ("Asia/Riyadh", 1, 1)
    assert riyadh["active_seconds"] == 120 and riyadh["units_completed"] == 1 and riyadh["works_read"] == 1
    assert riyadh["top_works"][0]["work"]["id"] == library.work.id
    assert c.get("/api/history/stats").json()["range"] == "30d"


def test_unknown_tz_is_422(as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    for tz in ("Mars/Base", "../etc/passwd", ""):
        r = c.get("/api/history/stats", params={"tz": tz})
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    assert c.get("/api/history/stats", params={"range": "9d"}).status_code == 422


def test_history_needs_a_profile(client: TestClient) -> None:
    assert client.get("/api/history").status_code in (401, 409)


def _put_notes(rec: Recorder, alice: ProfileRow, library: Library, *times: str) -> None:
    for unit, t in zip(library.units, times, strict=False):
        rec.note(ProgressNote(alice.id, unit.id, library.work.id, "read", 1.0, t))


def test_deleted_entry_is_not_written_again_api(
    rec: Recorder, conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    unit = library.units[0].id
    rec.note(ProgressNote(alice.id, unit, library.work.id, "partial", 0.1, "2026-12-20T10:00:00.000Z"))
    rec.note(ProgressNote(alice.id, unit, library.work.id, "partial", 0.2, "2026-12-20T10:01:00.000Z"))
    rec.flush()
    (entry,) = c.get("/api/history").json()["items"]
    assert c.delete(f"/api/history/{entry['id']}").status_code == 204
    rec.note(ProgressNote(alice.id, unit, library.work.id, "partial", 0.3, "2026-12-20T10:02:00.000Z"))
    rec.flush()
    assert c.get("/api/history").json()["items"] == []
    assert count(conn, "reading_history") == 0


def test_removing_one_pending_entry_keeps_the_others(
    rec: Recorder, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    _put_notes(rec, alice, library, "2026-12-20T10:00:00.000Z", "2026-12-20T10:05:00.000Z")
    items = c.get("/api/history").json()["items"]
    gone = next(e for e in items if e["unit"]["id"] == library.units[0].id)
    keep = next(e for e in items if e["unit"]["id"] == library.units[1].id)
    assert c.delete(f"/api/history/{gone['id']}").status_code == 204
    rec.flush()
    assert [e["id"] for e in c.get("/api/history").json()["items"]] == [keep["id"]]


def test_reading_while_paused_is_not_recorded_after_resume(
    rec: Recorder, conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    assert c.put("/api/history/settings", json={"enabled": False}).status_code == 200
    _put_notes(rec, alice, library, D1, "2026-12-20T10:05:00.000Z")
    assert c.put("/api/history/settings", json={"enabled": True}).status_code == 200
    rec.flush()
    assert count(conn, "reading_history") == 0


def test_pause_forgets_after_the_setting_commits(
    app: FastAPI,
    rec: Recorder,
    config: Any,
    alice: ProfileRow,
    as_alice: Callable[[], TestClient],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from oneshelf.db.connection import connect

    c = as_alice()
    seen: list[bool] = []
    real = rec.forget

    def spy(profile_id: str, work_id: str | None = None) -> None:
        other = connect(config.db_path)
        try:
            seen.append(history_repo.history_enabled(other, profile_id))
        finally:
            other.close()
        real(profile_id, work_id)

    monkeypatch.setattr(rec, "forget", spy)
    assert c.put("/api/history/settings", json={"enabled": False}).status_code == 200
    assert seen == [False]  # the setting was already committed when the recorder forgot


def test_paging_never_skips_a_stored_entry_behind_invisible_rows(
    rec: Recorder, conn: Any, alice: ProfileRow, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    stored(conn, alice.id, "s1", library, "2026-12-20T10:50:00.000Z")
    stored(conn, alice.id, "s2", library, "2026-12-20T10:40:00.000Z", work=library.hidden)
    stored(conn, alice.id, "s3", library, "2026-12-20T10:30:00.000Z", work=library.hidden)
    stored(conn, alice.id, "s4", library, "2026-12-20T10:20:00.000Z")
    _put_notes(rec, alice, library, "2026-12-20T10:10:00.000Z", "2026-12-20T10:05:00.000Z")
    ids: list[str] = []
    before: str | None = None
    while True:
        params: dict[str, Any] = {"limit": 2}
        if before:
            params["before"] = before
        body = c.get("/api/history", params=params).json()
        ids += [e["id"] for e in body["items"]]
        before = body["next_before"]
        if before is None:
            break
    assert ids[:2] == ["s1", "s4"]
    assert len(ids) == 4


def test_only_the_session_that_finishes_a_chapter_is_completed(
    library: Library, as_alice: Callable[[], TestClient], rec: Recorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [clock.now()]
    monkeypatch.setattr(clock, "now", lambda: now[0])
    c = as_alice()
    unit = library.units[0].id
    url = f"/api/progress/units/{unit}"
    revision = 0

    def turn(page: int, after_s: int = 10) -> None:
        nonlocal revision
        now[0] += timedelta(seconds=after_s)
        body = {
            "base_revision": revision,
            "locator": {"type": "pages", "page_index": page, "page_count": 10},
            "fraction": (page + 1) / 10,
            "client_id": "c",
        }
        r = c.put(url, json=body)
        assert r.status_code == 200, r.text
        revision = r.json()["revision"]

    def completed() -> list[bool]:
        return [e["completed"] for e in c.get("/api/history").json()["items"]]

    turn(0)
    turn(9)  # finishes it
    assert completed() == [True]
    later = 7200
    turn(8, later)  # turning pages of the finished chapter near its end
    turn(9)
    assert completed() == [False, True]
    turn(0, later)  # reading it again: the chapter was already finished before this session
    turn(9)
    assert completed()[0] is False
    c.post(f"{url}/read", json={"read": True})  # already read: nothing new was finished
    assert len(completed()) == 3
