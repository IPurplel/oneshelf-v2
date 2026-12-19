from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow
from tests import factories


def test_profile_b_cannot_see_or_touch_a_shelf(
    client: TestClient, conn: Any, as_profile: Callable[..., str], member: ProfileRow
) -> None:
    b = factories.make_profile(conn, name="B")
    w = factories.make_work(conn, title="Secret shelf")
    as_profile(client, member)
    assert client.put(f"/api/shelf/{w.id}", json={}).status_code == 201
    assert client.patch(f"/api/shelf/{w.id}", json={"is_favorite": True}).status_code == 200

    as_profile(client, b)
    assert client.get("/api/shelf").json() == {"items": []}
    assert client.get(f"/api/shelf/{w.id}").json() == {"entry": None}
    assert client.patch(f"/api/shelf/{w.id}", json={"is_favorite": False}).status_code == 404
    assert client.delete(f"/api/shelf/{w.id}").status_code == 204  # idempotent no-op for B
    as_profile(client, member)
    assert client.get(f"/api/shelf/{w.id}").json()["entry"]["is_favorite"] is True  # untouched


def test_settings_are_per_profile(
    client: TestClient, conn: Any, as_profile: Callable[..., str], member: ProfileRow
) -> None:
    b = factories.make_profile(conn, name="B")
    as_profile(client, member)
    assert client.patch("/api/me/settings", json={"content_languages": ["fr"]}).status_code == 200
    as_profile(client, b)
    assert client.get("/api/me/settings").json()["content_languages"] == ["en"]


def test_member_cannot_read_another_profiles_filter(
    client: TestClient, conn: Any, as_profile: Callable[..., str], member: ProfileRow
) -> None:
    other = factories.make_profile(conn, name="B")
    as_profile(client, member)
    r = client.get(f"/api/profiles/{other.id}/content-filter")
    assert r.status_code == 403 and r.json()["code"] == "OWNER_REQUIRED"


def test_a_profile_cannot_be_impersonated_through_another_sessions_cookie(
    client: TestClient, conn: Any, as_profile: Callable[..., str], member: ProfileRow
) -> None:
    as_profile(client, member)
    client.cookies.set("oneshelf_session", "forged-token")
    r = client.get("/api/me")
    assert r.status_code == 401 and r.json()["code"] == "PROFILE_REQUIRED"
