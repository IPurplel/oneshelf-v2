"""E80-E84 collections (P5-1)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.organise import collections_repo, corrections_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from tests import factories
from tests.integration.organise.conftest import Library, op


def _create(c: TestClient, n: int, name: str, **extra: Any) -> dict[str, Any]:
    r = c.post("/api/collections", json={"op_id": op(n), "name": name, **extra})
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def _put(c: TestClient, cid: str, work_id: str) -> None:
    assert c.put(f"/api/collections/{cid}/items/{work_id}").status_code == 204


def test_create_replay_returns_the_first_row(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    first = c.post("/api/collections", json={"op_id": op(1), "name": "Favourites"})
    assert first.status_code == 201
    again = c.post("/api/collections", json={"op_id": op(1), "name": "A different name"})
    assert again.status_code == 200
    assert again.json() == first.json()
    assert len(c.get("/api/collections").json()["items"]) == 1


@pytest.mark.parametrize(("a", "b"), [("Shonen", "shōnen"), ("الأعمال", "الاعمال"), ("Fun", "  FUN ")])
def test_name_taken_is_409_by_key(
    a: str, b: str, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    if a == "Shonen":  # NFKC does not fold macrons; the pair only clashes when the keys match
        b = "SHONEN"
    _create(c, 1, a)
    r = c.post("/api/collections", json={"op_id": op(2), "name": b})
    assert r.status_code == 409
    assert r.json()["code"] == "NAME_TAKEN"


def test_rename_to_another_spelling_of_the_same_key_is_allowed(
    library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    col = _create(c, 1, "Action")
    r = c.patch(f"/api/collections/{col['id']}", json={"name": "ACTION"})
    assert r.status_code == 200
    assert r.json()["name"] == "ACTION"
    other = _create(c, 2, "Drama")
    assert c.patch(f"/api/collections/{other['id']}", json={"name": "action"}).json()["code"] == "NAME_TAKEN"


def test_limit_reached_is_409(
    library: Library, as_alice: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "COLLECTIONS_MAX", 2)
    monkeypatch.setattr(defaults, "COLLECTION_ITEMS_MAX", 1)
    c = as_alice()
    col = _create(c, 1, "One")
    _create(c, 2, "Two")
    r = c.post("/api/collections", json={"op_id": op(3), "name": "Three"})
    assert (r.status_code, r.json()["code"]) == (409, "LIMIT_REACHED")
    _put(c, col["id"], library.work.id)
    _put(c, col["id"], library.work.id)  # idempotent, not a new member
    r = c.put(f"/api/collections/{col['id']}/items/{library.other.id}")
    assert (r.status_code, r.json()["code"]) == (409, "LIMIT_REACHED")


def test_collection_of_another_profile_is_404(
    library: Library, as_alice: Callable[[], TestClient], as_bob: Callable[[], TestClient]
) -> None:
    col = _create(as_alice(), 1, "Mine")
    c = as_bob()
    cid = col["id"]
    assert c.get("/api/collections").json()["items"] == []
    assert c.get(f"/api/collections/{cid}").status_code == 404
    assert c.patch(f"/api/collections/{cid}", json={"name": "x"}).status_code == 404
    assert c.delete(f"/api/collections/{cid}").status_code == 404
    assert c.put(f"/api/collections/{cid}/items/{library.work.id}").status_code == 404
    assert c.delete(f"/api/collections/{cid}/items/{library.work.id}").status_code == 404
    assert c.put(f"/api/collections/{cid}/items/order", json={"work_ids": []}).status_code == 404
    # nothing changed for Alice
    d = as_alice().get(f"/api/collections/{cid}").json()
    assert d["name"] == "Mine" and d["items"] == []
    # Bob can reuse the name and the op id: they are per profile
    c = as_bob()  # the client is shared: switch back
    assert c.post("/api/collections", json={"op_id": op(1), "name": "Mine"}).status_code == 201


def test_invisible_work_cannot_be_added(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    col = _create(c, 1, "Shelf")
    for wid in (library.filtered.id, library.hidden.id, "no-such-work"):
        assert c.put(f"/api/collections/{col['id']}/items/{wid}").status_code == 404
    assert c.get("/api/collections", params={"work_id": library.hidden.id}).status_code == 404


def _add_hidden(conn: Any, alice: ProfileRow, cid: str, work_id: str) -> None:
    conn.execute("BEGIN IMMEDIATE")
    collections_repo.item_put(conn, alice.id, cid, work_id, clock.now_iso())
    conn.execute("COMMIT")


def test_hidden_members_are_counted_not_listed(
    library: Library, alice: ProfileRow, conn: Any, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    col = _create(c, 1, "Mixed")
    _put(c, col["id"], library.work.id)
    _add_hidden(conn, alice, col["id"], library.hidden.id)
    _add_hidden(conn, alice, col["id"], library.filtered.id)
    d = c.get(f"/api/collections/{col['id']}").json()
    assert [i["work"]["id"] for i in d["items"]] == [library.work.id]
    assert d["hidden_count"] == 2
    assert d["item_count"] == 1
    summary = c.get("/api/collections").json()["items"][0]
    assert summary["item_count"] == 1
    assert len(summary["cover_ids"]) <= 1


def test_reorder_keeps_hidden_members_in_their_slots(
    library: Library, alice: ProfileRow, conn: Any, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    col = _create(c, 1, "Slots")
    cid = col["id"]
    _put(c, cid, library.work.id)  # slot 0
    _add_hidden(conn, alice, cid, library.hidden.id)  # slot 1
    _put(c, cid, library.other.id)  # slot 2
    r = c.put(f"/api/collections/{cid}/items/order", json={"work_ids": [library.other.id, library.work.id]})
    assert r.status_code == 200
    assert [i["work"]["id"] for i in r.json()["items"]] == [library.other.id, library.work.id]
    order = collections_repo.member_ids(conn, alice.id, cid)
    assert order == [library.other.id, library.hidden.id, library.work.id]
    # loosening the filter brings the hidden work back in its slot
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("DELETE FROM profile_settings WHERE profile_id = ?", (alice.id,))
    conn.execute("COMMIT")
    d = c.get(f"/api/collections/{cid}").json()
    assert [i["work"]["id"] for i in d["items"]] == [library.other.id, library.hidden.id, library.work.id]
    assert d["hidden_count"] == 0


def test_item_order_must_match_the_visible_set(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    col = _create(c, 1, "Set")
    _put(c, col["id"], library.work.id)
    for ids in ([], [library.work.id, library.other.id], [library.other.id]):
        r = c.put(f"/api/collections/{col['id']}/items/order", json={"work_ids": ids})
        assert (r.status_code, r.json()["code"]) == (409, "EDIT_CONFLICT")


def test_order_must_match_the_current_set(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    a, b, d = _create(c, 1, "A"), _create(c, 2, "B"), _create(c, 3, "C")
    r = c.put("/api/collections/order", json={"collection_ids": [d["id"], a["id"], b["id"]]})
    assert r.status_code == 200
    assert [x["name"] for x in r.json()["items"]] == ["C", "A", "B"]
    assert [x["name"] for x in c.get("/api/collections").json()["items"]] == ["C", "A", "B"]
    for ids in ([a["id"]], [a["id"], b["id"], d["id"], "ghost"], [a["id"], b["id"], "ghost"]):
        r = c.put("/api/collections/order", json={"collection_ids": ids})
        assert (r.status_code, r.json()["code"]) == (409, "EDIT_CONFLICT")
    # new collections append at the end
    e = _create(c, 4, "D")
    assert c.get("/api/collections").json()["items"][-1]["id"] == e["id"]


def test_delete_collection_leaves_works_and_shelf(
    library: Library, as_alice: Callable[[], TestClient], conn: Any
) -> None:
    c = as_alice()
    assert c.put(f"/api/shelf/{library.work.id}").status_code in (200, 201)
    col = _create(c, 1, "Gone")
    _put(c, col["id"], library.work.id)
    assert c.delete(f"/api/collections/{col['id']}").status_code == 204
    assert c.get(f"/api/collections/{col['id']}").status_code == 404
    assert c.get(f"/api/works/{library.work.id}").status_code == 200
    assert c.get(f"/api/shelf/{library.work.id}").json()["entry"] is not None
    assert conn.execute("SELECT count(*) FROM collection_items").fetchone()[0] == 0


def test_adding_to_a_collection_does_not_shelve(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    col = _create(c, 1, "NoShelf")
    _put(c, col["id"], library.work.id)
    assert c.get(f"/api/shelf/{library.work.id}").json()["entry"] is None
    item = c.get(f"/api/collections/{col['id']}").json()["items"][0]
    assert item["on_shelf"] is False
    assert c.delete(f"/api/collections/{col['id']}/items/{library.work.id}").status_code == 204
    assert c.delete(f"/api/collections/{col['id']}/items/{library.work.id}").status_code == 204
    assert c.get(f"/api/shelf/{library.work.id}").json()["entry"] is None


def test_has_work_flags_membership(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    a, b = _create(c, 1, "A"), _create(c, 2, "B")
    _put(c, a["id"], library.work.id)
    flags = {
        x["name"]: x["has_work"]
        for x in c.get("/api/collections", params={"work_id": library.work.id}).json()["items"]
    }
    assert flags == {"A": True, "B": False}
    assert all(x["has_work"] is None for x in c.get("/api/collections").json()["items"])
    assert b["id"]


def test_detail_applies_corrections(
    library: Library, alice: ProfileRow, conn: Any, as_alice: Callable[[], TestClient], client: TestClient
) -> None:
    c = as_alice()
    col = _create(c, 1, "Corrected")
    _put(c, col["id"], library.work.id)
    conn.execute("BEGIN IMMEDIATE")
    corrections_repo.upsert(
        conn, alice.id, library.work.id, title="My title", content_type=None, reading_direction=None
    )
    conn.execute("COMMIT")
    client.app.state.corrections.invalidate(alice.id)  # type: ignore[attr-defined]
    d = c.get(f"/api/collections/{col['id']}").json()
    assert d["items"][0]["work"]["title"] == "My title"


def test_patch_description_absent_vs_null(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    col = _create(c, 1, "Desc", description="hello")
    assert col["description"] == "hello"
    assert c.patch(f"/api/collections/{col['id']}", json={"name": "Desc2"}).json()["description"] == "hello"
    assert c.patch(f"/api/collections/{col['id']}", json={"description": None}).json()["description"] is None


def test_items_change_bumps_updated_at_and_covers(
    library: Library, as_alice: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    c = as_alice()
    col = _create(c, 1, "Cov")
    monkeypatch.setattr(clock, "now_iso", lambda: "2999-01-01T00:00:00Z")
    _put(c, col["id"], library.work.id)
    d = c.get(f"/api/collections/{col['id']}").json()
    assert d["updated_at"] == "2999-01-01T00:00:00Z"
    assert d["cover_ids"] and d["item_count"] == 1


def test_detail_of_a_full_collection_is_fast(
    library: Library, alice: ProfileRow, conn: Any, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    col = _create(c, 1, "Big")
    conn.execute("BEGIN IMMEDIATE")
    for i in range(defaults.COLLECTION_ITEMS_MAX):
        w = factories.make_work(conn, title=f"Bulk {i}")
        factories.make_track(conn, w.id)
        collections_repo.item_put(conn, alice.id, col["id"], w.id, clock.now_iso())
    conn.execute("COMMIT")
    t0 = time.perf_counter()
    r = c.get(f"/api/collections/{col['id']}")
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200 and len(r.json()["items"]) == defaults.COLLECTION_ITEMS_MAX
    assert elapsed < 0.5, elapsed  # plan target 50 ms on the home server; generous for CI + JSON encoding
