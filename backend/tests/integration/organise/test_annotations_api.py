"""E89-E92 bookmarks and highlights (P5-3)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.settings import defaults
from tests.integration.organise.conftest import Library, op

Who = Callable[[], TestClient]


def pages(i: int, n: int = 6) -> dict[str, Any]:
    return {"type": "pages", "page_index": i, "page_count": n}


def bm(n: int, i: int = 0, label: str | None = None) -> dict[str, Any]:
    return {"op_id": op(n), "locator": pages(i), "label": label}


def region(i: int = 0, y: float = 0.1) -> dict[str, Any]:
    return {"type": "page_region", "page_index": i, "page_count": 6, "x": 0.1, "y": y, "w": 0.3, "h": 0.1}


def hl(n: int, anchor: dict[str, Any] | None = None, note: str | None = None) -> dict[str, Any]:
    return {"op_id": op(n), "anchor": anchor or region(), "note": note}


def test_create_replay_returns_the_first_row(library: Library, as_alice: Who, conn: Any) -> None:
    c, u = as_alice(), library.units[0].id
    r1 = c.post(f"/api/units/{u}/bookmarks", json=bm(1, 2, "first"))
    assert r1.status_code == 201 and r1.json()["label"] == "first" and r1.json()["work_id"] == library.work.id
    r2 = c.post(f"/api/units/{u}/bookmarks", json=bm(1, 4, "second"))
    assert r2.status_code == 200 and r2.json() == r1.json()
    h1 = c.post(f"/api/units/{u}/highlights", json=hl(2, note="a"))
    assert h1.status_code == 201
    h2 = c.post(f"/api/units/{u}/highlights", json=hl(2, region(3), note="b"))
    assert h2.status_code == 200 and h2.json() == h1.json()
    assert conn.execute("SELECT count(*) FROM bookmarks").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM highlights").fetchone()[0] == 1


def test_unit_annotations_ordered_by_sort_key(library: Library, as_alice: Who) -> None:
    c, u = as_alice(), library.units[0].id
    for n, i in ((1, 4), (2, 1), (3, 3)):
        c.post(f"/api/units/{u}/bookmarks", json=bm(n, i))
    for n, y in ((4, 0.8), (5, 0.2)):
        c.post(f"/api/units/{u}/highlights", json=hl(n, region(2, y)))
    body = c.get(f"/api/units/{u}/annotations").json()
    assert body["unit_id"] == u
    assert [b["locator"]["page_index"] for b in body["bookmarks"]] == [1, 3, 4]
    assert [h["anchor"]["y"] for h in body["highlights"]] == [0.2, 0.8]


def test_patch_and_delete(library: Library, as_alice: Who) -> None:
    c, u = as_alice(), library.units[0].id
    b = c.post(f"/api/units/{u}/bookmarks", json=bm(1, 1, "x")).json()
    assert c.patch(f"/api/bookmarks/{b['id']}", json={"label": "y"}).json()["label"] == "y"
    assert c.patch(f"/api/bookmarks/{b['id']}", json={}).json()["label"] == "y"
    assert c.patch(f"/api/bookmarks/{b['id']}", json={"label": None}).json()["label"] is None
    h = c.post(f"/api/units/{u}/highlights", json=hl(2, note="n")).json()
    assert c.patch(f"/api/highlights/{h['id']}", json={"note": "m"}).json()["note"] == "m"
    assert c.delete(f"/api/bookmarks/{b['id']}").status_code == 204
    assert c.delete(f"/api/highlights/{h['id']}").status_code == 204
    assert c.delete(f"/api/bookmarks/{b['id']}").status_code == 404
    assert c.get(f"/api/units/{u}/annotations").json()["bookmarks"] == []


def test_caps_are_limit_reached(library: Library, as_alice: Who, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "BOOKMARKS_PER_UNIT_MAX", 2)
    monkeypatch.setattr(defaults, "HIGHLIGHTS_PER_UNIT_MAX", 2)
    c, u = as_alice(), library.units[0].id
    for n in (1, 2):
        assert c.post(f"/api/units/{u}/bookmarks", json=bm(n, n)).status_code == 201
        assert c.post(f"/api/units/{u}/highlights", json=hl(10 + n)).status_code == 201
    r = c.post(f"/api/units/{u}/bookmarks", json=bm(3, 3))
    assert r.status_code == 409 and r.json()["code"] == "LIMIT_REACHED"
    assert c.post(f"/api/units/{u}/highlights", json=hl(13)).json()["code"] == "LIMIT_REACHED"
    # a replay at the cap still answers the first row; another unit is unaffected
    assert c.post(f"/api/units/{u}/bookmarks", json=bm(1, 1)).status_code == 200
    assert c.post(f"/api/units/{library.units[1].id}/bookmarks", json=bm(4)).status_code == 201


def test_annotations_of_another_profile_are_404(library: Library, as_alice: Who, as_bob: Who) -> None:
    u = library.units[0].id
    b = as_alice().post(f"/api/units/{u}/bookmarks", json=bm(1)).json()
    h = as_alice().post(f"/api/units/{u}/highlights", json=hl(2)).json()
    bob = as_bob()
    for path in (f"/api/bookmarks/{b['id']}", f"/api/highlights/{h['id']}"):
        body = {"label": "z"} if "bookmarks" in path else {"note": "z"}
        assert bob.patch(path, json=body).status_code == 404
        assert bob.delete(path).status_code == 404
    assert bob.get(f"/api/units/{u}/annotations").json() == {"unit_id": u, "bookmarks": [], "highlights": []}
    assert bob.get(f"/api/works/{library.work.id}/annotations").json()["groups"] == []
    # same op id in another profile makes its own row, and Alice's is untouched
    assert bob.post(f"/api/units/{u}/bookmarks", json=bm(1)).status_code == 201
    assert as_alice().get(f"/api/units/{u}/annotations").json()["bookmarks"][0]["id"] == b["id"]


def test_unit_of_a_hidden_source_is_404(library: Library, conn: Any, as_alice: Who, as_bob: Who) -> None:
    from oneshelf.library import catalog_read

    track = catalog_read.list_tracks(conn, library.hidden.id)[0]
    unit = catalog_read.list_units(conn, track.id)[0]
    a = as_alice()
    assert a.get(f"/api/units/{unit.id}/annotations").status_code == 404
    assert a.post(f"/api/units/{unit.id}/bookmarks", json=bm(1)).status_code == 404
    assert a.post(f"/api/units/{unit.id}/highlights", json=hl(2)).status_code == 404
    assert a.get(f"/api/works/{library.hidden.id}/annotations").status_code == 404
    assert a.get(f"/api/works/{library.filtered.id}/annotations").status_code == 404
    b = as_bob()
    made = b.post(f"/api/units/{unit.id}/bookmarks", json=bm(3)).json()
    assert as_alice().patch(f"/api/bookmarks/{made['id']}", json={"label": "q"}).status_code == 404


def test_work_annotations_group_by_unit_in_track_order(library: Library, conn: Any, as_alice: Who) -> None:
    from tests import factories

    c = as_alice()
    second = factories.make_track(conn, library.work.id, source_id="fake", source_key="second")
    extra = factories.make_units(conn, second.id, 1)[0]
    hid = factories.make_track(conn, library.work.id, source_id="hiddensrc", source_key="h")
    hidden_unit = factories.make_units(conn, hid.id, 1)[0]
    conn.commit()
    u0, u1, u2 = (u.id for u in library.units)
    # created out of order; one unit without annotations; a hidden-source unit must vanish for Alice
    c.post(f"/api/units/{extra.id}/bookmarks", json=bm(1))
    c.post(f"/api/units/{u2}/highlights", json=hl(2))
    c.post(f"/api/units/{u0}/bookmarks", json=bm(3, 4))
    c.post(f"/api/units/{u0}/bookmarks", json=bm(4, 1))
    conn.execute(
        "INSERT INTO bookmarks(profile_id, id, op_id, unit_id, work_id, locator_json, sort_key, created_at,"
        " updated_at) SELECT id, 'x1', 'op-hidden-00001', ?, ?, '{}', 0, 'a', 'a' FROM profiles LIMIT 1",
        (hidden_unit.id, library.work.id),
    )
    conn.commit()
    groups = c.get(f"/api/works/{library.work.id}/annotations").json()["groups"]
    assert [g["unit"]["id"] for g in groups] == [u0, u2, extra.id]
    assert [b["locator"]["page_index"] for b in groups[0]["bookmarks"]] == [1, 4]
    assert groups[1]["highlights"] and groups[1]["bookmarks"] == []
    assert groups[0]["unit"]["track_id"] == library.units[0].track_id


def test_unit_annotations_use_the_unit_index(conn: Any) -> None:
    from oneshelf.organise import annotations_repo

    for name, q in (
        ("bookmarks", annotations_repo.LIST_BOOKMARKS_SQL),
        ("highlights", annotations_repo.LIST_HIGHLIGHTS_SQL),
    ):
        plan = " ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + q, ("p", "u")).fetchall())
        assert f"{name}_unit" in plan, plan


def test_get_writes_nothing(library: Library, conn: Any, as_alice: Who) -> None:
    c, u = as_alice(), library.units[0].id
    c.post(f"/api/units/{u}/bookmarks", json=bm(1))
    before = conn.execute("PRAGMA data_version").fetchone()[0]
    assert c.get(f"/api/units/{u}/annotations").status_code == 200
    assert c.get(f"/api/works/{library.work.id}/annotations").status_code == 200
    assert conn.execute("PRAGMA data_version").fetchone()[0] == before


def test_validation_errors_are_problem_json(library: Library, as_alice: Who) -> None:
    c, u = as_alice(), library.units[0].id
    r = c.post(f"/api/units/{u}/bookmarks", json={"op_id": "x", "locator": pages(0)})
    assert r.status_code == 422
