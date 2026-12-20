"""Fill every phase-5 table for one profile over HTTP (P5-12 guard, INV-23 and exit suites)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient

from tests.integration.organise.conftest import Library, op
from tests.unit.db.test_migration_0006 import PHASE5_TABLES

# Everything a profile owns besides the ten phase-5 tables, which a phase-5 action must never touch.
OTHER_PER_PROFILE = ("shelf_entries", "reading_state", "profile_settings")


@dataclass
class Organised:
    collection_id: str
    tag_id: str
    bookmark_id: str
    highlight_id: str
    smart_shelf_id: str
    history_id: str


def _ok(r: Any, *codes: int) -> Any:
    assert r.status_code in codes, (r.status_code, r.text)
    return r.json() if r.status_code != 204 else None


def organise(c: TestClient, lib: Library, who: str, k: int) -> Organised:
    """``c`` is already switched to the profile; ``who`` names its rows; ``k`` keeps op ids distinct."""
    w, u = lib.work, lib.units[0]
    _ok(c.put(f"/api/shelf/{w.id}"), 200, 201)
    col = _ok(c.post("/api/collections", json={"op_id": op(k + 1), "name": f"{who} reads"}), 201)["id"]
    _ok(c.put(f"/api/collections/{col}/items/{w.id}"), 204)
    _ok(c.put(f"/api/collections/{col}/items/{lib.other.id}"), 204)
    tag = _ok(c.post("/api/tags", json={"op_id": op(k + 2), "name": f"{who} tag"}), 201)["id"]
    _ok(c.put(f"/api/works/{w.id}/tags", json={"names": [f"{who} tag", f"{who} extra"]}), 200)
    _ok(c.put(f"/api/works/{w.id}/note", json={"text": f"{who}'s note", "base_revision": 0}), 200)
    page = {"type": "pages", "page_index": 1 if who == "Alice" else 3, "page_count": 6}
    bm = _ok(
        c.post(f"/api/units/{u.id}/bookmarks", json={"op_id": op(k + 3), "locator": page, "label": who}), 201
    )
    region = {"type": "page_region", "page_index": 2, "page_count": 6, "x": 0.1, "y": 0.1, "w": 0.3, "h": 0.1}
    hl = _ok(
        c.post(f"/api/units/{u.id}/highlights", json={"op_id": op(k + 4), "anchor": region, "note": who}), 201
    )
    _ok(c.put(f"/api/works/{w.id}/correction", json={"title": f"{who}'s title"}), 200)
    shelf = _ok(
        c.post(
            "/api/smart-shelves",
            json={"op_id": op(k + 5), "name": f"{who} smart", "query": {"tags_any": [tag]}},
        ),
        201,
    )["id"]
    progress = {"base_revision": 0, "locator": page, "fraction": 0.3, "client_id": who.lower()}
    _ok(c.put(f"/api/progress/units/{u.id}", json=progress), 200)
    _ok(
        c.post(f"/api/progress/units/{lib.units[1].id}/read", json={"read": True}), 200
    )  # a completed session
    c.app.state.history.flush()  # type: ignore[attr-defined]  # the recorder's background flush, now
    history = _ok(c.get("/api/history"), 200)["items"]
    assert history, "the progress write became a history session"
    return Organised(col, tag, bm["id"], hl["id"], shelf, history[0]["id"])


def dump(
    conn: Any, tables: tuple[str, ...] = PHASE5_TABLES + OTHER_PER_PROFILE
) -> dict[str, list[tuple[Any, ...]]]:
    """Every row of the given tables, sorted, to compare before/after."""
    out: dict[str, list[tuple[Any, ...]]] = {}
    for table in tables:
        out[table] = sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {table}"))  # noqa: S608
    return out


def rows_of(conn: Any, profile_id: str, tables: tuple[str, ...] = PHASE5_TABLES) -> dict[str, int]:
    return {
        t: int(conn.execute(f"SELECT COUNT(*) FROM {t} WHERE profile_id = ?", (profile_id,)).fetchone()[0])  # noqa: S608
        for t in tables
    }
