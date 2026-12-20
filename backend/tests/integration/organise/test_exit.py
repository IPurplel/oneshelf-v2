"""ROADMAP phase-5 exit (plan 0.2 item 1): two profiles organise the same work differently without seeing each
other's data."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from tests.integration.organise.conftest import Library
from tests.integration.organise.seed import Organised, organise

Who = Callable[[], TestClient]


def _view(c: TestClient, lib: Library) -> dict[str, Any]:
    """Everything the profile sees of its organise data on the shared work."""
    w, u = lib.work.id, lib.units[0].id
    unit = c.get(f"/api/units/{u}/annotations").json()
    work_annotations = c.get(f"/api/works/{w}/annotations").json()
    return {
        "collections": [x["name"] for x in c.get(f"/api/collections?work_id={w}").json()["items"]],
        "collection_ids": {x["id"] for x in c.get("/api/collections").json()["items"]},
        "tags": sorted(t["name"] for t in c.get(f"/api/works/{w}/tags").json()["tags"]),
        "all_tags": sorted(t["name"] for t in c.get("/api/tags").json()["items"]),
        "note": c.get(f"/api/works/{w}/note").json()["text"],
        "bookmarks": [b["label"] for b in unit["bookmarks"]],
        "highlights": [h["note"] for h in unit["highlights"]],
        "annotated_units": len(work_annotations["groups"]),
        "title": c.get(f"/api/works/{w}").json()["title"],
        "correction": c.get(f"/api/works/{w}/correction").json()["title"],
        "shelf_title": c.get("/api/shelf").json()["items"][0]["work"]["title"],
        "smart": [s["name"] for s in c.get("/api/smart-shelves").json()["items"]],
        "history_titles": {e["work"]["title"] for e in c.get("/api/history").json()["items"]},
    }


def test_two_profiles_organise_the_same_work_independently(
    library: Library, as_alice: Who, as_bob: Who
) -> None:
    a_ids: Organised = organise(as_alice(), library, "Alice", 0)
    b_ids: Organised = organise(as_bob(), library, "Bob", 100)
    alice, bob = _view(as_alice(), library), _view(as_bob(), library)

    assert alice == {
        "collections": ["Alice reads"],
        "collection_ids": {a_ids.collection_id},
        "tags": ["Alice extra", "Alice tag"],
        "all_tags": ["Alice extra", "Alice tag"],
        "note": "Alice's note",
        "bookmarks": ["Alice"],
        "highlights": ["Alice"],
        "annotated_units": 1,
        "title": "Alice's title",
        "correction": "Alice's title",
        "shelf_title": "Alice's title",
        "smart": ["Alice smart"],
        "history_titles": {"Alice's title"},
    }
    assert bob == {
        "collections": ["Bob reads"],
        "collection_ids": {b_ids.collection_id},
        "tags": ["Bob extra", "Bob tag"],
        "all_tags": ["Bob extra", "Bob tag"],
        "note": "Bob's note",
        "bookmarks": ["Bob"],
        "highlights": ["Bob"],
        "annotated_units": 1,
        "title": "Bob's title",
        "correction": "Bob's title",
        "shelf_title": "Bob's title",
        "smart": ["Bob smart"],
        "history_titles": {"Bob's title"},
    }
    # each smart shelf evaluates against its own profile's tag on the shared work
    for switch, shelf in ((as_alice, a_ids.smart_shelf_id), (as_bob, b_ids.smart_shelf_id)):
        items = (
            switch().get(f"/api/smart-shelves/{shelf}/items").json()["items"]
        )  # one client: switch per call
        assert [i["work"]["id"] for i in items] == [library.work.id]

    # Bob deleting his own organise data leaves Alice's view exactly as it was
    c = as_bob()
    assert c.delete(f"/api/collections/{b_ids.collection_id}").status_code == 204
    assert c.delete(f"/api/tags/{b_ids.tag_id}").status_code == 204
    assert c.delete(f"/api/works/{library.work.id}/correction").status_code == 204
    assert (
        c.put(f"/api/works/{library.work.id}/note", json={"text": "", "base_revision": 1}).status_code == 200
    )
    assert c.delete("/api/history").status_code == 204
    assert _view(as_alice(), library) == alice
