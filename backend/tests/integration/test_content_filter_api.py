from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.profiles.models import ProfileRow
from tests import factories

DEFAULT = {"mangadex": ["safe", "suggestive"]}


@pytest.fixture
def owner_client(client: TestClient, as_owner: Callable[[TestClient], str]) -> TestClient:
    as_owner(client)
    return client


def test_default_filter_for_everyone(
    owner_client: TestClient, owner: ProfileRow, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    assert owner_client.get(f"/api/profiles/{member.id}/content-filter").json() == DEFAULT
    assert owner_client.get(f"/api/profiles/{owner.id}/content-filter").json() == DEFAULT
    assert owner_client.get("/api/me/settings").json()["content_filter"] == DEFAULT
    as_profile(owner_client, member)
    assert owner_client.get("/api/me/settings").json()["content_filter"] == DEFAULT


def test_set_normalises_dedupes_and_orders(owner_client: TestClient, member: ProfileRow) -> None:
    r = owner_client.put(
        f"/api/profiles/{member.id}/content-filter",
        json={"mangadex": ["suggestive", "safe", "safe", "erotica"]},
    )
    assert r.status_code == 200 and r.json() == {"mangadex": ["safe", "suggestive", "erotica"]}
    assert owner_client.get(f"/api/profiles/{member.id}/content-filter").json() == r.json()


@pytest.mark.parametrize(
    "bad",
    [{"mangadex": []}, {"mangadex": ["nsfw"]}, {"gutenberg": ["safe"]}, {"mangadex": ["safe"], "x": []}, {}],
)
def test_invalid_filters_are_422(owner_client: TestClient, member: ProfileRow, bad: dict[str, Any]) -> None:
    r = owner_client.put(f"/api/profiles/{member.id}/content-filter", json=bad)
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    assert owner_client.get(f"/api/profiles/{member.id}/content-filter").json() == DEFAULT


def test_owner_can_set_its_own_filter_and_unknown_profile_is_404(
    owner_client: TestClient, owner: ProfileRow
) -> None:
    r = owner_client.put(f"/api/profiles/{owner.id}/content-filter", json={"mangadex": ["safe"]})
    assert r.json() == {"mangadex": ["safe"]}
    assert owner_client.get("/api/me/settings").json()["content_filter"] == {"mangadex": ["safe"]}
    assert owner_client.get("/api/profiles/nope/content-filter").status_code == 404
    assert (
        owner_client.put("/api/profiles/nope/content-filter", json={"mangadex": ["safe"]}).status_code == 404
    )


def test_member_cannot_read_or_set_and_patch_is_rejected(
    client: TestClient, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, member)
    assert client.get(f"/api/profiles/{member.id}/content-filter").json()["code"] == "OWNER_REQUIRED"
    assert (
        client.put(f"/api/profiles/{member.id}/content-filter", json={"mangadex": ["safe"]}).status_code
        == 403
    )
    r = client.patch("/api/me/settings", json={"content_filter": {"mangadex": ["safe", "pornographic"]}})
    assert r.status_code == 422
    assert client.get("/api/me/settings").json()["content_filter"] == DEFAULT


def test_one_profiles_filter_does_not_touch_another(
    owner_client: TestClient, conn: Any, member: ProfileRow
) -> None:
    b = factories.make_profile(conn, name="B")
    owner_client.put(f"/api/profiles/{member.id}/content-filter", json={"mangadex": ["safe", "erotica"]})
    assert owner_client.get(f"/api/profiles/{b.id}/content-filter").json() == DEFAULT


def test_deleting_a_profile_removes_its_filter_row(
    owner_client: TestClient, conn: Any, member: ProfileRow
) -> None:
    owner_client.put(f"/api/profiles/{member.id}/content-filter", json={"mangadex": ["safe"]})
    assert (
        conn.execute("SELECT count(*) FROM profile_settings WHERE profile_id = ?", (member.id,)).fetchone()[0]
        == 1
    )
    assert owner_client.delete(f"/api/profiles/{member.id}").status_code == 204
    assert (
        conn.execute("SELECT count(*) FROM profile_settings WHERE profile_id = ?", (member.id,)).fetchone()[0]
        == 0
    )


def test_shelf_hides_but_never_deletes_works_outside_the_filter(
    owner_client: TestClient, app: FastAPI, conn: Any, member: ProfileRow
) -> None:
    for rating in ("safe", "erotica", None):
        w = factories.make_work(conn, title=f"W {rating}", content_rating=rating)
        conn.execute(
            "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
            (member.id, w.id, "2026-01-01T00:00:00.000Z", "2026-01-01T00:00:00.000Z"),
        )
    kid = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50003))
    kid.cookies.set(SESSION_COOKIE, factories.make_session(conn, member.id))

    def shelf_titles() -> list[str]:
        return sorted(i["work"]["title"] for i in kid.get("/api/shelf").json()["items"])

    assert shelf_titles() == ["W None", "W safe"]  # the default filter: safe + suggestive, unrated always
    owner_client.put(f"/api/profiles/{member.id}/content-filter", json={"mangadex": ["safe", "erotica"]})
    kid.cookies.clear()  # the memoised session is unaffected by filters; the filter is read per request
    kid.cookies.set(SESSION_COOKIE, factories.make_session(conn, member.id))
    assert shelf_titles() == ["W None", "W erotica", "W safe"]
    owner_client.put(f"/api/profiles/{member.id}/content-filter", json={"mangadex": ["safe"]})
    assert shelf_titles() == ["W None", "W safe"]
    assert conn.execute("SELECT count(*) FROM shelf_entries").fetchone()[0] == 3  # never deleted


def test_a_work_outside_the_filter_cannot_be_added(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    w = factories.make_work(conn, content_rating="pornographic")
    as_profile(client, member)
    assert client.put(f"/api/shelf/{w.id}", json={}).status_code == 404
    assert conn.execute("SELECT count(*) FROM shelf_entries").fetchone()[0] == 0


def test_a_new_filter_applies_to_pages_already_being_read(
    client: TestClient,
    conn: Any,
    owner: ProfileRow,
    member: ProfileRow,
    as_owner: Callable[[TestClient], str],
    as_profile: Callable[..., str],
) -> None:
    """The reader memoises its per-unit verdict; the owner's change must drop it."""
    work, _, units = factories.seed_fake(conn)
    conn.execute("UPDATE works SET content_rating = 'suggestive' WHERE id = ?", (work.id,))
    page = f"/api/reader/units/{units[0].id}/pages/0"
    as_profile(client, member)
    assert client.get(page).status_code == 200
    as_owner(client)
    r = client.put(f"/api/profiles/{member.id}/content-filter", json={"mangadex": ["safe"]})
    assert r.status_code == 200
    as_profile(client, member)
    assert client.get(page).status_code == 404
