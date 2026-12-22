from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from tests.integration.reader.conftest import Seeded


def body(base: int, page: int = 0, count: int = 6, fraction: float = 0.2, **kw: Any) -> dict[str, Any]:
    return {
        "base_revision": base,
        "locator": {"type": "pages", "page_index": page, "page_count": count},
        "fraction": fraction,
        "client_id": "desktop",
        **kw,
    }


def test_unread_default_then_write_then_conflict(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    uid = seed().unit("fm-1").id
    d = signed_in.get(f"/api/progress/units/{uid}").json()
    assert d["revision"] == 0 and d["state"] == "unread" and d["locator"] is None
    r1 = signed_in.put(f"/api/progress/units/{uid}", json=body(0, 2))
    assert r1.status_code == 200 and r1.json()["revision"] == 1 and r1.json()["locator"]["page_index"] == 2
    r2 = signed_in.put(f"/api/progress/units/{uid}", json=body(1, 3, client_label="Phone"))
    assert r2.json()["revision"] == 2
    stale = signed_in.put(f"/api/progress/units/{uid}", json=body(1, 5))
    assert stale.status_code == 409 and stale.json()["code"] == "PROGRESS_CONFLICT"
    assert stale.json()["current"]["revision"] == 2 and stale.json()["current"]["client_label"] == "Phone"
    assert (
        signed_in.get(f"/api/progress/units/{uid}").json()["locator"]["page_index"] == 3
    )  # nothing was written


def test_invalid_locators_are_422(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    uid = seed().unit("fm-1").id
    for bad in (
        body(0, page=6, count=6),
        body(0, count=0),
        body(0, fraction=1.5),
        {**body(0), "locator": {"type": "epub", "spine_index": 0, "progression": 2, "spine_count": 1}},
        {**body(0), "client_id": ""},
    ):
        r = signed_in.put(f"/api/progress/units/{uid}", json=bad)
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    assert signed_in.get(f"/api/progress/units/{uid}").json()["revision"] == 0


def test_threshold_read_sticky_and_mark_unread(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    uid = seed().unit("fm-1").id
    assert (
        signed_in.put(f"/api/progress/units/{uid}", json=body(0, 5, fraction=0.98)).json()["state"] == "read"
    )
    p = signed_in.put(f"/api/progress/units/{uid}", json=body(1, 1, fraction=0.1)).json()
    assert p["state"] == "read" and p["revision"] == 2
    p = signed_in.post(f"/api/progress/units/{uid}/read", json={"read": False}).json()
    assert p["state"] == "unread" and p["locator"] is None and p["fraction"] is None and p["revision"] == 3
    p = signed_in.post(f"/api/progress/units/{uid}/read", json={"read": True}).json()
    assert p["state"] == "read" and p["revision"] == 4


def test_unknown_unit_and_work(signed_in: TestClient) -> None:
    assert signed_in.get("/api/progress/units/nope").status_code == 404
    assert signed_in.put("/api/progress/units/nope", json=body(0)).status_code == 404
    assert signed_in.post("/api/progress/units/nope/read", json={"read": True}).status_code == 404
    assert signed_in.get("/api/progress/works/nope").status_code == 404


def test_work_progress_and_continue(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    s = seed()
    a, b = s.unit("fm-1").id, s.unit("fm-2a").id
    signed_in.put(f"/api/progress/units/{a}", json=body(0, 5, fraction=1.0))
    signed_in.put(f"/api/progress/units/{b}", json=body(0, 1, fraction=0.3))
    wp = signed_in.get(f"/api/progress/works/{s.work.id}").json()
    assert (
        wp["last_unit_id"] == b and wp["units"][a]["state"] == "read" and wp["units"][b]["state"] == "partial"
    )
    items = signed_in.get("/api/progress/continue").json()["items"]
    assert [i["unit"]["id"] for i in items] == [b] and items[0]["state"] == "partial"
    signed_in.put(f"/api/progress/units/{b}", json=body(1, 5, fraction=1.0))
    items = signed_in.get("/api/progress/continue").json()["items"]
    assert (
        items[0]["state"] == "read" and items[0]["next_unit_id"] == s.unit("fm-3").id
    )  # external still suggested
    assert items[0]["next_unit"]["id"] == s.unit("fm-3").id
    assert items[0]["next_unit"]["number"] == s.unit("fm-3").number
    assert signed_in.get("/api/progress/continue?limit=0").status_code == 422
    assert signed_in.get("/api/progress/continue?limit=51").status_code == 422
