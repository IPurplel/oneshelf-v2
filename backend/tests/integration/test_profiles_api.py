from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults

New = dict[str, Any]


def new(name: str = "Kid", **kw: Any) -> New:
    return {"name": name, "avatar": "K", "color": "sky", **kw}


@pytest.fixture
def owner_client(client: TestClient, as_owner: Callable[[TestClient], str]) -> TestClient:
    as_owner(client)
    return client


def test_create_profile_defaults(owner_client: TestClient) -> None:
    r = owner_client.post("/api/profiles", json=new())
    assert r.status_code == 201
    j = r.json()
    assert j["has_pin"] is False and j["is_owner"] is False and j["ui_language"] == "ar"
    assert j["name"] == "Kid"


def test_list_is_open_owner_first_then_created(
    owner_client: TestClient, client: TestClient, owner: ProfileRow
) -> None:
    owner_client.post("/api/profiles", json=new("Zed"))
    owner_client.post("/api/profiles", json=new("Amy"))
    anon = TestClient(client.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50009))
    items = anon.get("/api/profiles").json()["items"]
    assert [p["name"] for p in items] == ["Owner", "Zed", "Amy"]
    assert items[0]["id"] == owner.id
    assert all("pin" not in p and "pin_hash" not in p for p in items)


def test_name_unique_case_insensitive(owner_client: TestClient) -> None:
    assert owner_client.post("/api/profiles", json=new("Sara")).status_code == 201
    r = owner_client.post("/api/profiles", json=new("sARA"))
    assert r.status_code == 409 and r.json()["code"] == "PROFILE_NAME_TAKEN"
    assert owner_client.post("/api/profiles", json=new("owner")).json()["code"] == "PROFILE_NAME_TAKEN"


def test_profile_limit(owner_client: TestClient) -> None:
    for i in range(defaults.MAX_PROFILES - 1):  # the owner is the first
        assert owner_client.post("/api/profiles", json=new(f"P{i}")).status_code == 201
    r = owner_client.post("/api/profiles", json=new("one more"))
    assert r.status_code == 409 and r.json()["code"] == "PROFILE_LIMIT"


def test_update_profile_and_name_clash(owner_client: TestClient) -> None:
    a = owner_client.post("/api/profiles", json=new("A")).json()
    owner_client.post("/api/profiles", json=new("B"))
    r = owner_client.patch(
        f"/api/profiles/{a['id']}", json={"name": "A2", "color": "plum", "ui_language": "en"}
    )
    assert r.status_code == 200
    assert (r.json()["name"], r.json()["color"], r.json()["ui_language"]) == ("A2", "plum", "en")
    assert (
        owner_client.patch(f"/api/profiles/{a['id']}", json={"name": "b"}).json()["code"]
        == "PROFILE_NAME_TAKEN"
    )
    assert owner_client.patch(f"/api/profiles/{a['id']}", json={"name": "A2"}).status_code == 200  # own name
    assert owner_client.patch("/api/profiles/zzz", json={"name": "x"}).status_code == 404


def test_patch_cannot_change_owner_flag(owner_client: TestClient) -> None:
    a = owner_client.post("/api/profiles", json=new("A")).json()
    assert owner_client.patch(f"/api/profiles/{a['id']}", json={"is_owner": True}).status_code == 422
    assert owner_client.patch("/api/me", json={"is_owner": False}).status_code == 422


def test_delete_profile_and_owner_protected(owner_client: TestClient, owner: ProfileRow) -> None:
    a = owner_client.post("/api/profiles", json=new("A")).json()
    assert owner_client.delete(f"/api/profiles/{a['id']}").status_code == 204
    assert owner_client.delete(f"/api/profiles/{a['id']}").status_code == 404
    r = owner_client.delete(f"/api/profiles/{owner.id}")
    assert r.status_code == 409 and r.json()["code"] == "CANNOT_DELETE_OWNER"


def test_member_gets_owner_required(
    client: TestClient, member: ProfileRow, as_profile: Callable[..., str], owner: ProfileRow
) -> None:
    as_profile(client, member)
    assert client.post("/api/profiles", json=new()).json()["code"] == "OWNER_REQUIRED"
    assert client.patch(f"/api/profiles/{member.id}", json={"name": "x"}).status_code == 403
    assert client.delete(f"/api/profiles/{owner.id}").status_code == 403


def test_me_get_and_patch(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> None:
    as_profile(client, member)
    assert client.get("/api/me").json()["id"] == member.id
    r = client.patch("/api/me", json={"name": "Renamed", "ui_language": "en"})
    assert r.status_code == 200 and r.json()["name"] == "Renamed"
    assert client.get("/api/me").json()["name"] == "Renamed"  # the session memo was invalidated
    assert client.get("/api/session").json()["profile"]["ui_language"] == "en"


def test_me_name_taken(
    client: TestClient, member: ProfileRow, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, member)
    assert client.patch("/api/me", json={"name": "OWNER"}).json()["code"] == "PROFILE_NAME_TAKEN"


def test_requires_a_profile(client: TestClient, owner: ProfileRow) -> None:
    for method, path in [("get", "/api/me"), ("get", "/api/me/settings"), ("get", "/api/shelf")]:
        r = getattr(client, method)(path)
        assert r.status_code == 401 and r.json()["code"] == "PROFILE_REQUIRED"
