from __future__ import annotations

import threading
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.api.deps import SESSION_COOKIE
from tests import factories


def body(pin: str, name: str = "Dad") -> dict[str, Any]:
    return {"name": name, "avatar": "D", "color": "forest", "pin": pin}


def test_state_before_setup(client: TestClient) -> None:
    r = client.get("/api/session")
    assert r.status_code == 200
    assert r.json() == {
        "profile": None,
        "setup_required": True,
        "locked_profile_id": None,
        "accounts_on": False,
        "sign_up_open": False,
        "password_change_required": False,
    }
    assert client.get("/api/profiles").json() == {"items": []}
    assert client.get("/api/me").json()["code"] == "SETUP_REQUIRED"


def test_setup_creates_owner_session_and_cookie(client: TestClient) -> None:
    pin = factories.random_pin()
    r = client.post("/api/setup", json=body(pin))
    assert r.status_code == 201
    j = r.json()
    assert j["setup_required"] is False and j["locked_profile_id"] is None
    p = j["profile"]
    assert p["is_owner"] is True and p["has_pin"] is True and p["ui_language"] == "ar"
    assert "pin" not in p and "pin_hash" not in p
    assert SESSION_COOKIE in client.cookies
    assert client.get("/api/session").json()["profile"]["id"] == p["id"]
    assert client.get("/api/me").status_code == 200  # the setup session is PIN-unlocked


def test_setup_twice_is_409(client: TestClient) -> None:
    assert client.post("/api/setup", json=body(factories.random_pin())).status_code == 201
    r = client.post("/api/setup", json=body(factories.random_pin(), "Other"))
    assert r.status_code == 409 and r.json()["code"] == "SETUP_ALREADY_DONE"


def test_setup_race_exactly_one_wins(app: FastAPI) -> None:
    results: list[int] = []
    barrier = threading.Barrier(2)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)):

        def go(name: str) -> None:
            c = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50001))
            barrier.wait()
            results.append(c.post("/api/setup", json=body(factories.random_pin(), name)).status_code)

        threads = [threading.Thread(target=go, args=(n,)) for n in ("A", "B")]
        [t.start() for t in threads]
        [t.join() for t in threads]
    assert sorted(results) == [201, 409]


def test_select_switch_and_delete_session(client: TestClient) -> None:
    pin = factories.random_pin()
    owner = client.post("/api/setup", json=body(pin)).json()["profile"]
    kid = client.post("/api/profiles", json={"name": "Kid", "avatar": "K", "color": "sky"}).json()
    r = client.put("/api/session", json={"profile_id": kid["id"], "client_label": "  Tablet  "})
    assert r.status_code == 200 and r.json()["profile"]["id"] == kid["id"]
    assert client.get("/api/session").json()["profile"]["id"] == kid["id"]
    back = client.put("/api/session", json={"profile_id": owner["id"], "pin": pin})
    assert back.status_code == 200 and back.json()["profile"]["is_owner"] is True
    assert client.delete("/api/session").status_code == 204
    assert client.get("/api/session").json()["profile"] is None
    assert client.get("/api/me").json()["code"] == "PROFILE_REQUIRED"


def test_select_unknown_profile_and_before_setup(client: TestClient) -> None:
    r = client.put("/api/session", json={"profile_id": "nope"})
    assert r.status_code == 409 and r.json()["code"] == "SETUP_REQUIRED"
    client.post("/api/setup", json=body(factories.random_pin()))
    r = client.put("/api/session", json={"profile_id": "nope"})
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_client_label_is_validated_and_stored(client: TestClient, conn: Any) -> None:
    client.post("/api/setup", json=body(factories.random_pin()))
    kid = client.post("/api/profiles", json={"name": "Kid", "avatar": "K", "color": "sky"}).json()
    r = client.put("/api/session", json={"profile_id": kid["id"], "client_label": "x" * 41})
    assert r.status_code == 422
    client.put("/api/session", json={"profile_id": kid["id"], "client_label": "  Tablet  "})
    labels = [row[0] for row in conn.execute("SELECT client_label FROM sessions")]
    assert "Tablet" in labels


def test_deleting_a_profile_ends_its_sessions(
    client: TestClient, as_owner: Any, member: Any, app: FastAPI
) -> None:
    as_owner(client)
    other = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50002))
    assert other.put("/api/session", json={"profile_id": member.id}).status_code == 200
    assert other.get("/api/me").status_code == 200
    assert client.delete(f"/api/profiles/{member.id}").status_code == 204
    r = other.get("/api/me")
    assert r.status_code == 401 and r.json()["code"] == "PROFILE_REQUIRED"


def test_cookie_secure_only_on_https(client: TestClient) -> None:
    r = client.post("/api/setup", json=body(factories.random_pin()))
    assert "secure" not in r.headers["set-cookie"].lower()
    assert "httponly" in r.headers["set-cookie"].lower()


@pytest.mark.parametrize("bad", ["", "   "])
def test_blank_name_rejected(client: TestClient, bad: str) -> None:
    r = client.post("/api/setup", json=body(factories.random_pin(), bad))
    assert r.status_code == 422


def test_cookie_is_secure_over_https(app: FastAPI, client: TestClient) -> None:
    https = TestClient(app, base_url="https://127.0.0.1", client=("127.0.0.1", 50004))
    r = https.post("/api/setup", json=body(factories.random_pin()))
    assert r.status_code == 201 and "secure" in r.headers["set-cookie"].lower()
