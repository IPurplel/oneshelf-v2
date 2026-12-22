"""E97-E99 smart shelves (P5-6). Organise tables are seeded directly so the tests do not depend on P5-1/2/3."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.core.text import normalize_key
from oneshelf.library.catalog_read import WorkRow
from oneshelf.profiles.models import ProfileRow
from tests import factories
from tests.integration.organise.conftest import Library, op

Client = Callable[[], TestClient]


def _tag(conn: Any, pid: str, name: str, *works: WorkRow) -> str:
    tid, now = new_id(), clock.now_iso()
    conn.execute(
        "INSERT INTO tags(profile_id,id,name,name_key,op_id,created_at,updated_at) VALUES (?,?,?,?,NULL,?,?)",
        (pid, tid, name, normalize_key(name), now, now),
    )
    for w in works:
        conn.execute(
            "INSERT INTO work_tags(profile_id,tag_id,work_id,added_at) VALUES (?,?,?,?)",
            (pid, tid, w.id, now),
        )
    conn.commit()
    return tid


def _collection(conn: Any, pid: str, name: str, *works: WorkRow) -> str:
    cid, now = new_id(), clock.now_iso()
    conn.execute(
        "INSERT INTO collections(profile_id,id,name,name_key,position,op_id,created_at,updated_at)"
        " VALUES (?,?,?,?,0,?,?,?)",
        (pid, cid, name, normalize_key(name), f"op-{cid[:12]}", now, now),
    )
    for i, w in enumerate(works):
        conn.execute(
            "INSERT INTO collection_items(profile_id,collection_id,work_id,position,added_at) VALUES (?,?,?,?,?)",
            (pid, cid, w.id, i, now),
        )
    conn.commit()
    return cid


def _read(conn: Any, pid: str, work: WorkRow, unit_id: str, state: str = "partial") -> None:
    conn.execute(
        "INSERT INTO reading_state(profile_id,unit_id,work_id,state,revision,updated_at) VALUES (?,?,?,?,1,?)",
        (pid, unit_id, work.id, state, clock.now_iso()),
    )
    conn.commit()


def _note(conn: Any, pid: str, work: WorkRow) -> None:
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO work_notes(profile_id,work_id,body,revision,created_at,updated_at) VALUES (?,?,?,1,?,?)",
        (pid, work.id, "n", now, now),
    )
    conn.commit()


def _bookmark(conn: Any, pid: str, work: WorkRow, unit_id: str) -> None:
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO bookmarks(profile_id,id,op_id,unit_id,work_id,locator_json,sort_key,created_at,updated_at)"
        " VALUES (?,?,?,?,?,'{}',0.5,?,?)",
        (pid, new_id(), f"op-{new_id()[:12]}", unit_id, work.id, now, now),
    )
    conn.commit()


def _shelve(c: TestClient, *works: WorkRow) -> None:
    for w in works:
        assert c.put(f"/api/shelf/{w.id}").status_code in (200, 201)


def _create(c: TestClient, n: int, name: str, **query: Any) -> dict[str, Any]:
    r = c.post("/api/smart-shelves", json={"op_id": op(n), "name": name, "query": query})
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def _ids(c: TestClient, **query: Any) -> list[str]:
    r = c.post("/api/smart-shelves/preview", json=query)
    assert r.status_code == 200, r.text
    return [i["work"]["id"] for i in r.json()["items"]]


def _extra(conn: Any, title: str, **kw: Any) -> WorkRow:
    w = factories.make_work(conn, title=title, **kw)
    factories.make_units(conn, factories.make_track(conn, w.id).id, 2)
    conn.commit()
    return w


def test_create_replay_returns_the_first_row(library: Library, as_alice: Client) -> None:
    c = as_alice()
    first = c.post("/api/smart-shelves", json={"op_id": op(1), "name": "One", "query": {"favorite": True}})
    again = c.post("/api/smart-shelves", json={"op_id": op(1), "name": "Other", "query": {}})
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert len(c.get("/api/smart-shelves").json()["items"]) == 1


def test_name_taken_by_key_and_limit(library: Library, as_alice: Client) -> None:
    c = as_alice()
    _create(c, 1, "الأعمال")
    r = c.post("/api/smart-shelves", json={"op_id": op(2), "name": "الاعمال", "query": {}})
    assert (r.status_code, r.json()["code"]) == (409, "NAME_TAKEN")


def test_limit_reached(library: Library, as_alice: Client, monkeypatch: Any) -> None:
    from oneshelf.organise import smart

    monkeypatch.setattr(smart.defaults, "SMART_SHELVES_MAX", 2)
    c = as_alice()
    _create(c, 1, "a")
    _create(c, 2, "b")
    r = c.post("/api/smart-shelves", json={"op_id": op(3), "name": "c", "query": {}})
    assert (r.status_code, r.json()["code"]) == (409, "LIMIT_REACHED")


def test_patch_delete_and_order(library: Library, as_alice: Client) -> None:
    c = as_alice()
    a, b = _create(c, 1, "A"), _create(c, 2, "B")
    r = c.patch(f"/api/smart-shelves/{a['id']}", json={"name": "AA", "query": {"favorite": True}})
    assert r.status_code == 200 and r.json()["name"] == "AA" and r.json()["query"]["favorite"] is True
    assert c.patch(f"/api/smart-shelves/{a['id']}", json={"name": "B"}).json()["code"] == "NAME_TAKEN"
    assert c.patch(f"/api/smart-shelves/{a['id']}", json={"name": "AA"}).status_code == 200
    r = c.put("/api/smart-shelves/order", json={"smart_shelf_ids": [b["id"], a["id"]]})
    assert [s["id"] for s in r.json()["items"]] == [b["id"], a["id"]]
    bad = c.put("/api/smart-shelves/order", json={"smart_shelf_ids": [b["id"]]})
    assert (bad.status_code, bad.json()["code"]) == (409, "EDIT_CONFLICT")
    assert c.delete(f"/api/smart-shelves/{a['id']}").status_code == 204
    assert c.get(f"/api/smart-shelves/{a['id']}").status_code == 404
    assert c.get(f"/api/smart-shelves/{b['id']}").json()["name"] == "B"


def test_each_filter_alone(conn: Any, library: Library, alice: ProfileRow, as_alice: Client) -> None:
    c = as_alice()
    w, o = library.work, library.other
    _shelve(c, w)
    assert c.patch(f"/api/shelf/{w.id}", json={"is_favorite": True}).status_code == 200
    t = _tag(conn, alice.id, "x", w)
    col = _collection(conn, alice.id, "col", o)
    _read(conn, alice.id, w, library.units[0].id)
    _note(conn, alice.id, o)
    _bookmark(conn, alice.id, w, library.units[0].id)
    assert set(_ids(c)) == {w.id, o.id}  # the library = everything the profile organised
    assert _ids(c, on_shelf=True) == [w.id]
    assert _ids(c, on_shelf=False) == [o.id]
    assert _ids(c, favorite=True) == [w.id]
    assert _ids(c, favorite=False) == [o.id]
    assert _ids(c, states=["reading"]) == [w.id]
    assert _ids(c, states=["unread"]) == [o.id]
    assert _ids(c, tags_all=[t]) == [w.id]
    assert _ids(c, tags_any=[t]) == [w.id]
    assert _ids(c, tags_none=[t]) == [o.id]
    assert _ids(c, collections_any=[col]) == [o.id]
    assert _ids(c, sources=["fake"]) == [w.id, o.id] or set(_ids(c, sources=["fake"])) == {w.id, o.id}
    assert _ids(c, sources=["hiddensrc"]) == []
    assert _ids(c, content_types=["book"]) == [o.id]
    assert _ids(c, has_note=True) == [o.id]
    assert _ids(c, has_note=False) == [w.id]
    assert _ids(c, has_annotations=True) == [w.id]
    assert _ids(c, has_annotations=False) == [o.id]
    assert _ids(c, text="ون") == [w.id]


def test_completed_state(conn: Any, library: Library, alice: ProfileRow, as_alice: Client) -> None:
    c = as_alice()
    _shelve(c, library.work, library.other)
    c.patch(f"/api/shelf/{library.work.id}", json={"completed": True})
    _read(conn, alice.id, library.other, library.units[0].id)
    assert _ids(c, states=["completed"]) == [library.work.id]
    assert _ids(c, states=["reading"]) == [library.other.id]  # progress and not completed
    assert set(_ids(c, states=["reading", "completed"])) == {library.work.id, library.other.id}
    assert _ids(c, states=["unread"]) == []


def test_filters_combine_with_and(conn: Any, library: Library, alice: ProfileRow, as_alice: Client) -> None:
    c = as_alice()
    w, o = library.work, library.other
    _shelve(c, w, o)
    c.patch(f"/api/shelf/{w.id}", json={"is_favorite": True})
    _tag(conn, alice.id, "t", w, o)
    t = _tag(conn, alice.id, "u", o)
    assert set(_ids(c, on_shelf=True)) == {w.id, o.id}
    assert _ids(c, on_shelf=True, favorite=True) == [w.id]
    assert _ids(c, on_shelf=True, favorite=True, tags_any=[t]) == []
    assert _ids(c, content_types=["book"], favorite=False) == [o.id]


def test_tags_all_any_none(conn: Any, library: Library, alice: ProfileRow, as_alice: Client) -> None:
    c = as_alice()
    w, o = library.work, library.other
    third = _extra(conn, "Third")
    a = _tag(conn, alice.id, "a", w, o)
    b = _tag(conn, alice.id, "b", o, third)
    assert _ids(c, tags_all=[a, b]) == [o.id]
    assert set(_ids(c, tags_any=[a, b])) == {w.id, o.id, third.id}
    assert _ids(c, tags_any=[a], tags_none=[b]) == [w.id]
    assert _ids(c, tags_none=[a]) == [third.id]


def test_deleted_ids_are_dropped_while_a_live_id_remains(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    a = _tag(conn, alice.id, "a", library.work)
    col = _collection(conn, alice.id, "c", library.work)
    gone = new_id()
    shelf = _create(
        c, 1, "S", tags_all=[a, gone], tags_any=[a, gone], tags_none=[gone], collections_any=[col, gone]
    )
    r = c.get(f"/api/smart-shelves/{shelf['id']}/items")
    assert [i["work"]["id"] for i in r.json()["items"]] == [library.work.id]


def test_tags_all_with_every_id_gone_matches_nothing(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _shelve(c, library.work, library.other)
    assert _ids(c, tags_all=[new_id()]) == []


def test_tags_any_with_every_id_gone_matches_nothing(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _shelve(c, library.work, library.other)
    assert _ids(c, tags_any=[new_id(), new_id()]) == []


def test_collections_any_with_every_id_gone_matches_nothing(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _shelve(c, library.work, library.other)
    assert _ids(c, collections_any=[new_id()]) == []


def test_tags_none_with_every_id_gone_excludes_nothing(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _shelve(c, library.work, library.other)
    assert set(_ids(c, tags_none=[new_id()])) == {library.work.id, library.other.id}


def test_a_tag_deleted_after_saving_empties_the_shelf(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _shelve(c, library.work)
    a = _tag(conn, alice.id, "a", library.work)
    shelf = _create(c, 1, "S", tags_any=[a])
    conn.execute("DELETE FROM work_tags WHERE profile_id = ? AND tag_id = ?", (alice.id, a))
    conn.execute("DELETE FROM tags WHERE profile_id = ? AND id = ?", (alice.id, a))
    conn.commit()
    r = c.get(f"/api/smart-shelves/{shelf['id']}/items")
    assert r.json()["items"] == []


def test_other_profiles_tag_ids_are_ignored(
    conn: Any, library: Library, alice: ProfileRow, bob: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _shelve(c, library.work, library.other)
    _tag(conn, alice.id, "mine", library.work)
    bobs = _tag(conn, bob.id, "bobs", library.other)
    assert _ids(c, tags_any=[bobs]) == []  # foreign id = gone id: the filter matches nothing
    assert set(_ids(c, tags_none=[bobs])) == {library.work.id, library.other.id}


def test_text_matches_the_corrected_title_and_folds_arabic(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    w = _extra(conn, "Plain", creator="محمّد الأحمد")
    _tag(conn, alice.id, "t", w, library.work)
    assert _ids(c, text="plain") == [w.id]
    assert _ids(c, text="محمد الاحمد") == [w.id]  # folded creator
    from oneshelf.organise import corrections_repo

    corrections_repo.upsert(
        conn, alice.id, library.work.id, title="Shōnen Ark", content_type=None, reading_direction=None
    )
    conn.commit()
    c.app.state.corrections.invalidate(alice.id)  # type: ignore[attr-defined]  # what E96 does after a write
    assert _ids(c, text="shonen") == [library.work.id] or _ids(c, text="shōnen") == [library.work.id]
    assert _ids(c, text="ون بيس") == []  # the corrected title replaced the source title
    r = c.post("/api/smart-shelves/preview", json={"text": "shōnen"})
    assert r.json()["items"][0]["work"]["title"] == "Shōnen Ark"


def test_content_type_uses_the_correction(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    from oneshelf.organise import corrections_repo

    _tag(conn, alice.id, "t", library.work)
    corrections_repo.upsert(
        conn, alice.id, library.work.id, title=None, content_type="comic", reading_direction=None
    )
    conn.commit()
    assert _ids(c, content_types=["comic"]) == [library.work.id]
    assert _ids(c, content_types=["manga"]) == []


def test_invisible_works_never_match(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _tag(conn, alice.id, "t", library.work, library.filtered, library.hidden)
    assert _ids(c) == [library.work.id]
    assert _ids(c, tags_any=[_tag(conn, alice.id, "u", library.hidden)]) == []


def test_preview_writes_nothing(conn: Any, library: Library, alice: ProfileRow, as_alice: Client) -> None:
    c = as_alice()
    _tag(conn, alice.id, "t", library.work)
    before = conn.total_changes
    versions = conn.execute("PRAGMA data_version").fetchone()[0]
    _ids(c, favorite=False)
    assert conn.execute("SELECT count(*) FROM smart_shelves").fetchone()[0] == 0
    assert conn.execute("PRAGMA data_version").fetchone()[0] == versions
    assert conn.total_changes == before


def test_items_are_capped_and_marked_truncated(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client, monkeypatch: Any
) -> None:
    from oneshelf.organise import smart

    monkeypatch.setattr(smart.defaults, "SMART_SHELF_ITEMS_MAX", 3)
    extras = [_extra(conn, f"W{i}") for i in range(5)]
    _tag(conn, alice.id, "t", *extras)
    c = as_alice()
    r = c.post("/api/smart-shelves/preview", json={"sort": "title"}).json()
    assert len(r["items"]) == 3 and r["truncated"] is True and r["smart_shelf_id"] is None
    r = c.post("/api/smart-shelves/preview", json={"text": "w1"}).json()
    assert len(r["items"]) == 1 and r["truncated"] is False


def test_sorts(conn: Any, library: Library, alice: ProfileRow, as_alice: Client) -> None:
    c = as_alice()
    a, b, d = _extra(conn, "Bravo"), _extra(conn, "Alpha"), _extra(conn, "Delta")
    _tag(conn, alice.id, "t", a, b, d)
    assert _ids(c, sort="title") == [b.id, a.id, d.id]
    ua = conn.execute(
        "SELECT u.id FROM units u JOIN tracks t ON t.id=u.track_id WHERE t.work_id=?", (d.id,)
    ).fetchall()
    for u in ua:
        _read(conn, alice.id, d, u["id"], "read")
    assert _ids(c, sort="progress")[0] == d.id
    assert _ids(c, sort="recent")[0] == d.id
    assert set(_ids(c, sort="added")) == {a.id, b.id, d.id}


def test_item_shape_has_entry_and_progress(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    c = as_alice()
    _shelve(c, library.work)
    _read(conn, alice.id, library.work, library.units[1].id, "read")
    item = c.post("/api/smart-shelves/preview", json={"on_shelf": True}).json()["items"][0]
    assert item["entry"]["work_id"] == library.work.id
    assert item["progress"]["read_units"] == 1 and item["progress"]["total_units"] == 3
    assert item["progress"]["last_unit_id"] == library.units[1].id
    assert item["work"]["cover_id"]
    off = c.post("/api/smart-shelves/preview", json={"on_shelf": False}).json()["items"]
    assert off == []


def test_smart_shelf_of_another_profile_is_404(library: Library, as_alice: Client, as_bob: Client) -> None:
    shelf = _create(as_alice(), 1, "Mine")
    b = as_bob()
    for method, url, body in (
        ("get", f"/api/smart-shelves/{shelf['id']}", None),
        ("patch", f"/api/smart-shelves/{shelf['id']}", {"name": "x"}),
        ("delete", f"/api/smart-shelves/{shelf['id']}", None),
        ("get", f"/api/smart-shelves/{shelf['id']}/items", None),
    ):
        r = getattr(b, method)(url, **({"json": body} if body else {}))
        assert (r.status_code, r.json()["code"]) == (404, "NOT_FOUND"), url
    assert b.get("/api/smart-shelves").json()["items"] == []
    r = b.put("/api/smart-shelves/order", json={"smart_shelf_ids": [shelf["id"]]})
    assert r.status_code == 409
    assert as_alice().get(f"/api/smart-shelves/{shelf['id']}").status_code == 200


def test_items_of_a_large_library_are_fast(
    conn: Any, library: Library, alice: ProfileRow, as_alice: Client
) -> None:
    now = clock.now_iso()
    tid = _tag(conn, alice.id, "bulk")
    for i in range(3000):
        wid = new_id()
        conn.execute(
            "INSERT INTO works(id,title,content_type,search_key,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (wid, f"Bulk {i}", "manga", f"bulk {i}", now, now),
        )
        conn.execute(
            "INSERT INTO work_tags(profile_id,tag_id,work_id,added_at) VALUES (?,?,?,?)",
            (alice.id, tid, wid, now),
        )
    conn.commit()
    c = as_alice()
    start = time.perf_counter()
    r = c.post("/api/smart-shelves/preview", json={"tags_any": [tid], "text": "bulk", "sort": "progress"})
    elapsed = time.perf_counter() - start
    assert r.status_code == 200 and r.json()["truncated"] is True
    assert elapsed < 1.0, elapsed


def test_unread_rows_are_not_reading_activity(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    unit = library.units[0].id
    collection = c.post("/api/collections", json={"op_id": op(90), "name": "c"}).json()["id"]
    c.put(f"/api/collections/{collection}/items/{library.work.id}")
    c.post(f"/api/progress/units/{unit}/read", json={"read": True})
    c.post(f"/api/progress/units/{unit}/read", json={"read": False})
    item = c.get(f"/api/collections/{collection}").json()["items"][0]
    assert item["progress"]["last_unit_id"] is None and item["progress"]["last_read_at"] is None

    def matches(n: int, states: list[str]) -> list[dict]:  # type: ignore[type-arg]
        made = c.post(
            "/api/smart-shelves", json={"op_id": op(n), "name": f"s{n}", "query": {"states": states}}
        )
        assert made.status_code == 201, made.text
        return c.get(f"/api/smart-shelves/{made.json()['id']}/items").json()["items"]  # type: ignore[no-any-return]

    assert matches(91, ["reading"]) == []
    [row] = matches(92, ["unread"])
    assert row["progress"]["last_unit_id"] is None and row["progress"]["last_read_at"] is None
    c.delete(f"/api/collections/{collection}")
    assert matches(93, ["unread"]) == []  # an unread row alone does not put a work in the library
