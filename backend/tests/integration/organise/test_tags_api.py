"""E85-E87 tags (P5-2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.profiles import repo as profiles_repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from tests import factories
from tests.integration.organise.conftest import Library, op


def _create(c: TestClient, n: int, name: str) -> dict:  # type: ignore[type-arg]
    r = c.post("/api/tags", json={"op_id": op(n), "name": name})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _put(c: TestClient, work_id: str, names: list[str]) -> dict:  # type: ignore[type-arg]
    r = c.put(f"/api/works/{work_id}/tags", json={"names": names})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def test_create_replay_returns_the_first_row(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    first = _create(c, 1, "Favourite")
    again = c.post("/api/tags", json={"op_id": op(1), "name": "Something else"})
    assert again.status_code == 200
    assert again.json() == first
    assert len(c.get("/api/tags").json()["items"]) == 1


def test_name_taken_is_409_by_key(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    _create(c, 1, "الأعمال")
    r = c.post("/api/tags", json={"op_id": op(2), "name": "الاعمال"})
    assert r.status_code == 409 and r.json()["code"] == "NAME_TAKEN"


def test_tag_rename_case_only_is_allowed(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    t = _create(c, 1, "sci-fi")
    r = c.patch(f"/api/tags/{t['id']}", json={"name": "Sci-Fi"})
    assert r.status_code == 200 and r.json()["name"] == "Sci-Fi"
    other = _create(c, 2, "horror")
    clash = c.patch(f"/api/tags/{other['id']}", json={"name": "SCI-FI"})
    assert clash.status_code == 409 and clash.json()["code"] == "NAME_TAKEN"


def test_work_tags_put_reuses_by_key_and_creates_missing(
    library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    existing = _create(c, 1, "Action")
    out = _put(c, library.work.id, ["action", "Drama"])
    names = {t["name"]: t["id"] for t in out["tags"]}
    assert names["Action"] == existing["id"] or names.get("action") == existing["id"]
    assert len(out["tags"]) == 2
    assert len(c.get("/api/tags").json()["items"]) == 2
    assert c.get(f"/api/works/{library.work.id}/tags").json() == out
    cleared = _put(c, library.work.id, [])
    assert cleared["tags"] == []
    assert len(c.get("/api/tags").json()["items"]) == 2  # tags stay


def test_work_tags_cap_is_validation_error(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    names = [f"t{i}" for i in range(defaults.TAGS_PER_WORK_MAX + 1)]
    r = c.put(f"/api/works/{library.work.id}/tags", json={"names": names})
    assert r.status_code == 422


def test_tags_max_is_limit_reached(
    library: Library, as_alice: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "TAGS_MAX", 2)
    c = as_alice()
    _create(c, 1, "a")
    _create(c, 2, "b")
    r = c.post("/api/tags", json={"op_id": op(3), "name": "c"})
    assert r.status_code == 409 and r.json()["code"] == "LIMIT_REACHED"
    r = c.put(f"/api/works/{library.work.id}/tags", json={"names": ["a", "new"]})
    assert r.status_code == 409 and r.json()["code"] == "LIMIT_REACHED"
    assert c.get(f"/api/works/{library.work.id}/tags").json()["tags"] == []  # nothing half-applied
    assert _put(c, library.work.id, ["a", "b"])["tags"]  # existing names still fine


def test_tag_delete_removes_links_only(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    out = _put(c, library.work.id, ["x", "y"])
    x = next(t for t in out["tags"] if t["name"] == "x")
    assert c.delete(f"/api/tags/{x['id']}").status_code == 204
    assert [t["name"] for t in c.get(f"/api/works/{library.work.id}/tags").json()["tags"]] == ["y"]
    assert c.get(f"/api/works/{library.work.id}").status_code == 200
    assert c.delete(f"/api/tags/{x['id']}").status_code == 404


def test_tag_counts_skip_invisible_works(
    library: Library,
    alice: ProfileRow,
    conn: Any,
    as_alice: Callable[[], TestClient],
    as_bob: Callable[[], TestClient],
) -> None:
    b = as_bob()
    _put(b, library.hidden.id, ["shared"])  # Bob may see the hidden-source work
    _put(b, library.work.id, ["shared"])
    assert {t["name"]: t["work_count"] for t in b.get("/api/tags").json()["items"]} == {"shared": 2}
    a = as_alice()
    _put(a, library.work.id, ["shared"])
    elsewhere = factories.make_work(conn, title="Elsewhere")
    factories.make_units(conn, factories.make_track(conn, elsewhere.id, source_id="othersrc").id, 1)
    conn.commit()
    _put(a, elsewhere.id, ["shared"])
    assert a.get("/api/tags").json()["items"][0]["work_count"] == 2
    # the owner hides the source of `work`: it drops out of the count, the link stays (hidden, never deleted)
    profiles_repo.put_settings(conn, alice.id, {"hidden_sources": {"source_ids": ["hiddensrc", "fake"]}})
    conn.commit()
    assert a.get("/api/tags").json()["items"][0]["work_count"] == 1
    assert a.get(f"/api/works/{library.work.id}/tags").status_code == 404
    profiles_repo.put_settings(conn, alice.id, {"hidden_sources": {"source_ids": ["hiddensrc"]}})
    conn.commit()
    assert a.get("/api/tags").json()["items"][0]["work_count"] == 2


def test_tags_of_another_profile_are_404(
    library: Library, as_alice: Callable[[], TestClient], as_bob: Callable[[], TestClient]
) -> None:
    a = as_alice()
    t = _create(a, 1, "mine")
    _put(a, library.work.id, ["mine"])
    b = as_bob()
    assert b.get("/api/tags").json()["items"] == []
    assert b.patch(f"/api/tags/{t['id']}", json={"name": "x"}).status_code == 404
    assert b.delete(f"/api/tags/{t['id']}").status_code == 404
    assert b.get(f"/api/works/{library.work.id}/tags").json()["tags"] == []
    assert as_alice().get("/api/tags").json()["items"][0]["name"] == "mine"


def test_work_tags_of_an_invisible_work_are_404(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    for w in (library.filtered.id, library.hidden.id, "nope"):
        assert c.get(f"/api/works/{w}/tags").status_code == 404
        assert c.put(f"/api/works/{w}/tags", json={"names": ["a"]}).status_code == 404


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("post", "/api/tags", {"op_id": op(1), "name": "\u0640"}),
        ("post", "/api/collections", {"op_id": op(1), "name": "\u0640\u0640"}),
        ("post", "/api/smart-shelves", {"op_id": op(1), "name": "\u0640", "query": {}}),
        ("patch", "/api/tags/nope", {"name": "\u0640"}),
        ("patch", "/api/collections/nope", {"name": "\u0640"}),
        ("patch", "/api/smart-shelves/nope", {"name": "\u0640"}),
        ("put", "/api/works/{work}/tags", {"names": ["\u064e"]}),
    ],
)
def test_a_name_with_an_empty_key_is_422(
    library: Library, as_alice: Callable[[], TestClient], method: str, url: str, body: dict[str, Any]
) -> None:
    r = as_alice().request(method, url.format(work=library.work.id), json=body)
    assert r.status_code == 422, r.text
