from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.profiles.models import ProfileRow
from tests import factories


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> TestClient:
    as_profile(client, member)
    return client


def add(me: TestClient, work_id: str) -> Any:
    return me.put(f"/api/shelf/{work_id}", json={})


def read(
    conn: Any, profile: ProfileRow, work_id: str, unit_id: str, state: str = "partial", at: str | None = None
) -> None:
    conn.execute(
        "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at) VALUES (?,?,?,?,1,?)",
        (profile.id, unit_id, work_id, state, at or clock.now_iso()),
    )


def titles(r: Any) -> list[str]:
    assert r.status_code == 200, r.text
    return [i["work"]["title"] for i in r.json()["items"]]


def test_put_is_idempotent_201_then_200(me: TestClient, conn: Any) -> None:
    w = factories.make_work(conn)
    r1 = add(me, w.id)
    assert r1.status_code == 201 and r1.json()["work_id"] == w.id and r1.json()["is_favorite"] is False
    assert r1.json()["completed_at"] is None
    r2 = add(me, w.id)
    assert r2.status_code == 200 and r2.json() == r1.json()
    assert me.get(f"/api/shelf/{w.id}").json() == {"entry": r1.json()}


def test_unknown_work_is_404_and_empty_state(me: TestClient, conn: Any) -> None:
    assert add(me, "nope").status_code == 404
    assert me.get("/api/shelf/nope").status_code == 404
    w = factories.make_work(conn)
    assert me.get(f"/api/shelf/{w.id}").json() == {"entry": None}
    assert me.patch(f"/api/shelf/{w.id}", json={"is_favorite": True}).status_code == 404


def test_patch_favorite_and_completed(me: TestClient, conn: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    w = factories.make_work(conn)
    add(me, w.id)
    r = me.patch(f"/api/shelf/{w.id}", json={"is_favorite": True, "completed": True})
    assert r.status_code == 200
    first_done = r.json()["completed_at"]
    assert r.json()["is_favorite"] is True and first_done is not None
    again = me.patch(f"/api/shelf/{w.id}", json={"completed": True}).json()
    assert again["completed_at"] == first_done  # unchanged if already set
    cleared = me.patch(f"/api/shelf/{w.id}", json={"completed": False}).json()
    assert cleared["completed_at"] is None and cleared["is_favorite"] is True
    assert me.patch(f"/api/shelf/{w.id}", json={"bogus": 1}).status_code == 422


def test_delete_is_idempotent_and_keeps_progress(me: TestClient, conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn)
    t = factories.make_track(conn, w.id)
    (u,) = factories.make_units(conn, t.id, 1)
    add(me, w.id)
    read(conn, member, w.id, u.id)
    assert me.delete(f"/api/shelf/{w.id}").status_code == 204
    assert me.delete(f"/api/shelf/{w.id}").status_code == 204
    assert me.get(f"/api/shelf/{w.id}").json() == {"entry": None}
    assert (
        conn.execute("SELECT count(*) FROM reading_state WHERE profile_id = ?", (member.id,)).fetchone()[0]
        == 1
    )


def seed_shelf(me: TestClient, conn: Any, member: ProfileRow) -> dict[str, Any]:
    """A reading, B completed, C favorite, D plain; with distinct timestamps."""
    out: dict[str, Any] = {}
    for name in ("Alpha", "Bravo", "Charlie", "Delta"):
        w = factories.make_work(conn, title=name)
        t = factories.make_track(conn, w.id)
        us = factories.make_units(conn, t.id, 4)
        out[name] = (w, us)
        add(me, w.id)
    conn.execute(
        "UPDATE shelf_entries SET added_at = ?, updated_at = ? WHERE work_id = ?",
        ("2026-01-01T00:00:01.000Z",) * 2 + (out["Alpha"][0].id,),
    )
    conn.execute(
        "UPDATE shelf_entries SET added_at = ?, updated_at = ? WHERE work_id = ?",
        ("2026-01-01T00:00:02.000Z",) * 2 + (out["Bravo"][0].id,),
    )
    conn.execute(
        "UPDATE shelf_entries SET added_at = ?, updated_at = ? WHERE work_id = ?",
        ("2026-01-01T00:00:03.000Z",) * 2 + (out["Charlie"][0].id,),
    )
    conn.execute(
        "UPDATE shelf_entries SET added_at = ?, updated_at = ? WHERE work_id = ?",
        ("2026-01-01T00:00:04.000Z",) * 2 + (out["Delta"][0].id,),
    )
    me.patch(f"/api/shelf/{out['Bravo'][0].id}", json={"completed": True})
    me.patch(f"/api/shelf/{out['Charlie'][0].id}", json={"is_favorite": True})
    conn.execute("UPDATE shelf_entries SET updated_at = '2026-01-01T00:00:03.000Z'")
    # Alpha was read most recently; Bravo (completed) also has progress
    read(conn, member, out["Alpha"][0].id, out["Alpha"][1][0].id, "read", "2026-02-01T00:00:00.000Z")
    read(conn, member, out["Alpha"][0].id, out["Alpha"][1][1].id, "partial", "2026-02-02T00:00:00.000Z")
    read(conn, member, out["Bravo"][0].id, out["Bravo"][1][0].id, "read", "2026-01-15T00:00:00.000Z")
    return out


def test_views(me: TestClient, conn: Any, member: ProfileRow) -> None:
    seed_shelf(me, conn, member)
    assert sorted(titles(me.get("/api/shelf"))) == ["Alpha", "Bravo", "Charlie", "Delta"]
    assert titles(me.get("/api/shelf?view=reading")) == ["Alpha"]  # Bravo has progress but is completed
    assert titles(me.get("/api/shelf?view=completed")) == ["Bravo"]
    assert titles(me.get("/api/shelf?view=favorites")) == ["Charlie"]
    assert me.get("/api/shelf?view=nope").status_code == 422


def test_sorts(me: TestClient, conn: Any, member: ProfileRow) -> None:
    seed_shelf(me, conn, member)
    # recent = greatest(entry.updated_at, last reading update): Alpha 02-02, Bravo 01-15, others 01-01 (Charlie..)
    assert titles(me.get("/api/shelf"))[:2] == ["Alpha", "Bravo"]
    assert titles(me.get("/api/shelf?sort=recent"))[:2] == ["Alpha", "Bravo"]
    assert titles(me.get("/api/shelf?sort=title")) == ["Alpha", "Bravo", "Charlie", "Delta"]
    assert titles(me.get("/api/shelf?sort=added")) == ["Delta", "Charlie", "Bravo", "Alpha"]
    assert me.get("/api/shelf?sort=nope").status_code == 422


def test_progress_fields(me: TestClient, conn: Any, member: ProfileRow) -> None:
    seeded = seed_shelf(me, conn, member)
    alpha = next(i for i in me.get("/api/shelf").json()["items"] if i["work"]["title"] == "Alpha")
    assert alpha["progress"]["total_units"] == 4 and alpha["progress"]["read_units"] == 1
    assert alpha["progress"]["last_unit_id"] == seeded["Alpha"][1][1].id
    assert alpha["progress"]["last_read_at"] == "2026-02-02T00:00:00.000Z"
    delta = next(i for i in me.get("/api/shelf").json()["items"] if i["work"]["title"] == "Delta")
    assert delta["progress"] == {
        "last_unit_id": None,
        "last_read_at": None,
        "read_units": 0,
        "total_units": 4,
    }
    assert alpha["entry"]["work_id"] == alpha["work"]["id"]


def test_total_units_ignores_missing_and_unavailable(me: TestClient, conn: Any) -> None:
    w = factories.make_work(conn)
    t = factories.make_track(conn, w.id)
    us = factories.make_units(conn, t.id, 4)
    conn.execute("UPDATE units SET missing_since = ? WHERE id = ?", (clock.now_iso(), us[0].id))
    conn.execute("UPDATE units SET availability = 'unavailable' WHERE id = ?", (us[1].id,))
    add(me, w.id)
    assert me.get("/api/shelf").json()["items"][0]["progress"]["total_units"] == 2


def test_cover_id_comes_from_the_works_track(me: TestClient, conn: Any) -> None:
    w = factories.make_work(conn)
    t = factories.make_track(conn, w.id, cover_url="https://example.org/c.jpg")
    add(me, w.id)
    from oneshelf.library.catalog_read import cover_id_for

    assert me.get("/api/shelf").json()["items"][0]["work"]["cover_id"] == cover_id_for(
        t.source_id, "https://example.org/c.jpg"
    )


def test_query_matches_arabic_variants_and_escapes_wildcards(me: TestClient, conn: Any) -> None:
    for title in ("أحمد والقمر", "100% Sure", "Plain_Name", "Other"):
        add(me, factories.make_work(conn, title=title).id)
    assert titles(me.get("/api/shelf", params={"q": "احمد"})) == ["أحمد والقمر"]
    assert titles(me.get("/api/shelf", params={"q": "أحمد"})) == ["أحمد والقمر"]
    assert titles(me.get("/api/shelf", params={"q": "%"})) == ["100% Sure"]
    assert titles(me.get("/api/shelf", params={"q": "_"})) == ["Plain_Name"]
    assert sorted(titles(me.get("/api/shelf", params={"q": "  "}))) == sorted(
        ["أحمد والقمر", "100% Sure", "Plain_Name", "Other"]
    )
    assert me.get("/api/shelf", params={"q": "x" * 101}).status_code == 422


def test_deleting_the_profile_cascades_the_shelf(
    client: TestClient, conn: Any, as_owner: Callable[[TestClient], str], member: ProfileRow
) -> None:
    w = factories.make_work(conn)
    conn.execute(
        "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
        (member.id, w.id, clock.now_iso(), clock.now_iso()),
    )
    as_owner(client)
    assert client.delete(f"/api/profiles/{member.id}").status_code == 204
    assert conn.execute("SELECT count(*) FROM shelf_entries").fetchone()[0] == 0


def test_a_unit_marked_unread_is_not_reading_activity(me: TestClient, conn: Any, member: ProfileRow) -> None:
    work, _, units = factories.seed_fake(conn)
    add(me, work.id)
    read(conn, member, work.id, units[2].id, "partial", "2026-01-02T00:00:00.000Z")
    read(conn, member, work.id, units[0].id, "unread", "2026-01-03T00:00:00.000Z")
    item = me.get("/api/shelf?view=reading").json()["items"][0]
    assert item["progress"]["last_unit_id"] == units[2].id
    assert item["progress"]["last_read_at"] == "2026-01-02T00:00:00.000Z"
    progress = me.get(f"/api/progress/works/{work.id}").json()
    assert progress["last_unit_id"] == units[2].id
    assert progress["last_read_at"] == "2026-01-02T00:00:00.000Z"
    assert progress["units"][units[0].id]["state"] == "unread"

    me.post(f"/api/progress/units/{units[2].id}/read", json={"read": False})
    assert me.get("/api/shelf?view=reading").json()["items"] == []
    assert me.get(f"/api/progress/works/{work.id}").json()["last_unit_id"] is None
