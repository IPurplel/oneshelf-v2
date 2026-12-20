"""P-1 guard (plan 0.2 item 2): every phase-5 route answers 404 to another profile's ids and changes nothing.

Bob's session addresses Alice's collections, tags, bookmarks, highlights, history entries and smart shelves on
every E80-E99 route that takes an id; work- and unit-scoped routes are addressed with a work and a unit Bob may
not see. A dump of the ten phase-5 tables (plus shelf, progress and settings) must be identical afterwards.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests import factories
from tests.integration.organise.conftest import Library, op
from tests.integration.organise.seed import Organised, dump, organise

Who = Callable[[], TestClient]

PAGE = {"type": "pages", "page_index": 0, "page_count": 6}
REGION = {"type": "page_region", "page_index": 0, "page_count": 6, "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.1}

# (method, path template, body). Templates name Alice's objects ({col}, {tag}, {bm}, {hl}, {hist}, {smart}) or a
# work/unit Bob may not see ({work}, {unit}); {mine} is a work Bob can see (for routes that need one besides).
ROUTES: list[tuple[str, str, Any]] = [
    # E80-E84 collections
    ("GET", "/api/collections?work_id={work}", None),
    ("GET", "/api/collections/{col}", None),
    ("PATCH", "/api/collections/{col}", {"name": "Taken by Bob"}),
    ("DELETE", "/api/collections/{col}", None),
    ("PUT", "/api/collections/{col}/items/order", {"work_ids": []}),
    ("PUT", "/api/collections/{col}/items/{mine}", None),
    ("DELETE", "/api/collections/{col}/items/{mine}", None),
    # E85-E87 tags
    ("PATCH", "/api/tags/{tag}", {"name": "Renamed by Bob"}),
    ("DELETE", "/api/tags/{tag}", None),
    ("GET", "/api/works/{work}/tags", None),
    ("PUT", "/api/works/{work}/tags", {"names": ["bob"]}),
    # E88 note
    ("GET", "/api/works/{work}/note", None),
    ("PUT", "/api/works/{work}/note", {"text": "bob", "base_revision": 0}),
    # E89-E92 annotations
    ("GET", "/api/units/{unit}/annotations", None),
    ("GET", "/api/works/{work}/annotations", None),
    ("POST", "/api/units/{unit}/bookmarks", {"op_id": op(900), "locator": PAGE, "label": None}),
    ("PATCH", "/api/bookmarks/{bm}", {"label": "bob"}),
    ("DELETE", "/api/bookmarks/{bm}", None),
    ("POST", "/api/units/{unit}/highlights", {"op_id": op(901), "anchor": REGION, "note": None}),
    ("PATCH", "/api/highlights/{hl}", {"note": "bob"}),
    ("DELETE", "/api/highlights/{hl}", None),
    # E93 history
    ("DELETE", "/api/history?work_id={work}", None),
    ("DELETE", "/api/history/{hist}", None),
    # E96 correction
    ("GET", "/api/works/{work}/correction", None),
    ("PUT", "/api/works/{work}/correction", {"title": "bob"}),
    ("DELETE", "/api/works/{work}/correction", None),
    # E97-E99 smart shelves
    ("GET", "/api/smart-shelves/{smart}", None),
    ("PATCH", "/api/smart-shelves/{smart}", {"name": "Bob's now"}),
    ("DELETE", "/api/smart-shelves/{smart}", None),
    ("GET", "/api/smart-shelves/{smart}/items", None),
]


@pytest.fixture
def alices(library: Library, as_alice: Who) -> Organised:
    return organise(as_alice(), library, "Alice", 0)


@pytest.fixture
def unseen_unit(conn: Any, library: Library) -> str:
    """A unit of the filtered work, which no member may see (the shared fixture gives that work no unit)."""
    track = conn.execute("SELECT id FROM tracks WHERE work_id = ?", (library.filtered.id,)).fetchone()["id"]
    unit = factories.make_units(conn, track, 1)[0].id
    conn.commit()
    return unit


def _fill(template: str, a: Organised, lib: Library, unit: str) -> str:
    return template.format(
        col=a.collection_id,
        tag=a.tag_id,
        bm=a.bookmark_id,
        hl=a.highlight_id,
        hist=a.history_id,
        smart=a.smart_shelf_id,
        work=lib.filtered.id,  # outside every member's default content filter
        unit=unit,
        mine=lib.other.id,
    )


@pytest.mark.parametrize(("method", "template", "body"), ROUTES, ids=[f"{m} {p}" for m, p, _ in ROUTES])
def test_every_phase5_endpoint_answers_404_for_another_profiles_ids(
    method: str,
    template: str,
    body: Any,
    conn: Any,
    library: Library,
    alices: Organised,
    unseen_unit: str,
    as_bob: Who,
) -> None:
    path = _fill(template, alices, library, unseen_unit)
    before = dump(conn)
    r = as_bob().request(method, path, json=body)
    assert r.status_code == 404, (method, path, r.status_code, r.text)
    assert r.json()["code"] == "NOT_FOUND"
    assert dump(conn) == before, f"{method} {path} changed a row"


def test_the_guard_table_covers_every_phase5_route_that_takes_an_id() -> None:
    """A new phase-5 route with a path parameter must be added to ROUTES (or to the exemptions below)."""
    from oneshelf.api import annotations, collections, corrections, history, notes, smart_shelves, tags

    exempt = {("PUT", "/collections/order"), ("PUT", "/smart-shelves/order")}  # bodies of ids: 409, see below
    guarded = {(m, p.split("?")[0].removeprefix("/api")) for m, p, _ in ROUTES}
    names = {"col": "collection_id", "tag": "tag_id", "bm": "bookmark_id", "hl": "highlight_id"}
    names |= {
        "hist": "session_id",
        "smart": "shelf_id",
        "work": "work_id",
        "unit": "unit_id",
        "mine": "work_id",
    }
    guarded = {(m, p.format(**{k: "{" + v + "}" for k, v in names.items()})) for m, p in guarded}
    missing = []
    for module in (collections, tags, notes, annotations, history, corrections, smart_shelves):
        for route in module.router.routes:
            path = route.path  # type: ignore[attr-defined]
            for method in route.methods:  # type: ignore[attr-defined]
                if "{" in path and (method, path) not in guarded and (method, path) not in exempt:
                    missing.append((method, path))
    assert missing == []


def test_orders_naming_another_profiles_ids_are_refused_and_change_nothing(
    conn: Any, library: Library, alices: Organised, as_bob: Who
) -> None:
    before = dump(conn)
    c = as_bob()
    r = c.put("/api/collections/order", json={"collection_ids": [alices.collection_id]})
    assert (r.status_code, r.json()["code"]) == (409, "EDIT_CONFLICT")
    r = c.put("/api/smart-shelves/order", json={"smart_shelf_ids": [alices.smart_shelf_id]})
    assert (r.status_code, r.json()["code"]) == (409, "EDIT_CONFLICT")
    assert dump(conn) == before


def test_a_preview_naming_another_profiles_tag_matches_nothing(
    conn: Any, library: Library, alices: Organised, as_bob: Who
) -> None:
    c = as_bob()
    assert c.put(f"/api/shelf/{library.work.id}").status_code in (200, 201)
    before = dump(conn)
    r = c.post("/api/smart-shelves/preview", json={"tags_any": [alices.tag_id]})
    assert r.status_code == 200
    assert r.json()["items"] == []  # Alice's tag is unknown to Bob: an emptied *_any matches nothing
    assert dump(conn) == before
