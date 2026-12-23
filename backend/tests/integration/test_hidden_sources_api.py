"""O-8 / E45: the owner hides sources per profile; a hidden source behaves as not found for that profile on every
entry point, its works vanish from shelf and "Continue reading" (never deleted) and return when unhidden."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.profiles.models import ProfileRow
from tests import factories

AsProfile = Callable[..., str]


def url(profile_id: str) -> str:
    return f"/api/profiles/{profile_id}/hidden-sources"


@pytest.fixture
def owner_client(client: TestClient, owner: ProfileRow, as_profile: AsProfile) -> TestClient:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    return client


def hide(c: TestClient, profile: ProfileRow, ids: list[str]) -> Any:
    return c.put(url(profile.id), json={"source_ids": ids})


# ---- the endpoint ---------------------------------------------------------------------------
def test_owner_reads_and_writes_the_list(owner_client: TestClient, member: ProfileRow) -> None:
    assert owner_client.get(url(member.id)).json() == {"source_ids": []}
    r = hide(owner_client, member, ["fake", "fake"])
    assert r.status_code == 200 and r.json() == {"source_ids": ["fake"]}
    assert owner_client.get(url(member.id)).json() == {"source_ids": ["fake"]}
    assert hide(owner_client, member, []).json() == {"source_ids": []}


def test_a_member_cannot_read_or_write_it(
    client: TestClient, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    assert client.get(url(member.id)).status_code == 403
    assert client.put(url(member.id), json={"source_ids": ["fake"]}).status_code == 403


def test_a_locked_owner_session_is_refused(
    client: TestClient, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, owner)  # PIN not verified
    assert client.put(url(member.id), json={"source_ids": ["fake"]}).status_code == 401


def test_unknown_source_id_is_422_and_nothing_is_stored(owner_client: TestClient, member: ProfileRow) -> None:
    r = hide(owner_client, member, ["fake", "no-such-source"])
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    assert owner_client.get(url(member.id)).json() == {"source_ids": []}


def test_unknown_profile_is_404(owner_client: TestClient) -> None:
    assert owner_client.get(url("nope")).status_code == 404
    assert owner_client.put(url("nope"), json={"source_ids": ["fake"]}).status_code == 404


def test_malformed_body_is_422(owner_client: TestClient, member: ProfileRow) -> None:
    for body in ({"source_ids": [""]}, {"source_ids": ["x" * 41]}, {"nope": []}):
        assert owner_client.put(url(member.id), json=body).status_code == 422


def test_it_is_stored_per_profile_in_profile_settings(
    owner_client: TestClient, conn: Any, member: ProfileRow
) -> None:
    other = factories.make_profile(conn, name="Other")
    hide(owner_client, member, ["fake"])
    assert owner_client.get(url(other.id)).json() == {"source_ids": []}
    row = conn.execute(
        "SELECT value_json FROM profile_settings WHERE profile_id = ? AND key = 'hidden_sources'",
        (member.id,),
    ).fetchone()
    assert row is not None and "fake" in row["value_json"]


# ---- the effect -----------------------------------------------------------------------------
def resolve(c: TestClient) -> Any:
    return c.post(
        "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-manga", "language": "en"}
    )


def test_a_hidden_source_is_not_found_on_every_entry_point(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    work, track, units = factories.seed_fake(conn, "fake-manga", "en")
    readable = next(u for u in units if u.source_key == "fm-1")
    as_profile(client, member)
    assert any(s["id"] == "fake" for s in client.get("/api/sources").json()["items"])
    assert client.get(f"/api/reader/units/{readable.id}/pages").status_code == 200  # warms the reader memo
    assert client.put(f"/api/shelf/{work.id}").status_code == 201

    as_profile(client, owner, pin_verified_at=clock.now_iso())
    assert hide(client, member, ["fake"]).status_code == 200

    as_profile(client, member)
    assert all(s["id"] != "fake" for s in client.get("/api/sources").json()["items"])  # E18
    assert client.get("/api/sources/fake/search", params={"q": "fake"}).status_code == 404  # E20
    assert client.get("/api/sources/fake/latest").status_code == 404  # E43
    assert resolve(client).status_code == 404  # E22
    add = client.post(f"/api/works/{work.id}/tracks", json={"source_id": "fake", "language": "ar"})
    assert add.status_code == 404  # E25
    assert client.get(f"/api/tracks/{track.id}/units").status_code == 404  # E26
    assert client.post(f"/api/tracks/{track.id}/refresh").status_code == 404  # E27
    assert client.get(f"/api/tracks/{track.id}/preferences").status_code == 404  # E44
    assert client.get(f"/api/works/{work.id}").status_code == 404  # E23
    assert client.get(f"/api/works/{work.id}/languages").status_code == 404  # E24
    rid = readable.id
    for path in ("", "/pages", "/pages/0", "/book", "/book/spine/0"):  # E29-E33 (the memo was warm)
        r = client.get(f"/api/reader/units/{rid}{path}")
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", path
    assert client.put(f"/api/shelf/{work.id}").status_code == 404
    assert client.get(f"/api/shelf/{work.id}").status_code == 404


def test_shelf_and_continue_hide_the_works_and_unhiding_restores_them(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    work, _, units = factories.seed_fake(conn, "fake-manga", "en")
    unit = next(u for u in units if u.source_key == "fm-1")
    as_profile(client, member)
    client.put(f"/api/shelf/{work.id}")
    assert client.post(f"/api/progress/units/{unit.id}/read", json={"read": True}).status_code == 200
    assert [i["work"]["id"] for i in client.get("/api/shelf").json()["items"]] == [work.id]
    assert [i["work"]["id"] for i in client.get("/api/progress/continue").json()["items"]] == [work.id]

    as_profile(client, owner, pin_verified_at=clock.now_iso())
    hide(client, member, ["fake"])
    as_profile(client, member)
    assert client.get("/api/shelf").json()["items"] == []
    assert client.get("/api/shelf", params={"view": "reading"}).json()["items"] == []
    assert client.get("/api/progress/continue").json()["items"] == []
    n = conn.execute("SELECT count(*) FROM shelf_entries WHERE profile_id = ?", (member.id,)).fetchone()[0]
    assert n == 1  # hidden, never deleted

    as_profile(client, owner, pin_verified_at=clock.now_iso())
    hide(client, member, [])
    as_profile(client, member)
    assert [i["work"]["id"] for i in client.get("/api/shelf").json()["items"]] == [work.id]
    assert [i["work"]["id"] for i in client.get("/api/progress/continue").json()["items"]] == [work.id]


def test_another_profile_is_unaffected(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    other = factories.make_profile(conn, name="Other")
    work, track, _ = factories.seed_fake(conn, "fake-manga", "en")
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    hide(client, member, ["fake"])
    as_profile(client, other)
    assert any(s["id"] == "fake" for s in client.get("/api/sources").json()["items"])
    assert client.get("/api/sources/fake/latest").status_code == 200
    assert client.get(f"/api/works/{work.id}").status_code == 200
    assert client.get(f"/api/tracks/{track.id}/units").status_code == 200
    assert client.put(f"/api/shelf/{work.id}").status_code == 201


def test_the_owner_can_list_hidden_sources_to_manage_them(
    client: TestClient, owner: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    hide(client, owner, ["fake"])
    assert all(s["id"] != "fake" for s in client.get("/api/sources").json()["items"])
    full = client.get("/api/sources", params={"include_hidden": "true"}).json()["items"]
    assert any(s["id"] == "fake" for s in full)


def test_include_hidden_is_ignored_for_a_member(
    client: TestClient, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    hide(client, member, ["fake"])
    as_profile(client, member)
    items = client.get("/api/sources", params={"include_hidden": "true"}).json()["items"]
    assert all(s["id"] != "fake" for s in items)


def test_progress_routes_and_shelf_patch_are_404_for_a_hidden_source(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    work, _, units = factories.seed_fake(conn, "fake-manga", "en")
    unit = next(u for u in units if u.source_key == "fm-1")
    as_profile(client, member)
    client.put(f"/api/shelf/{work.id}")
    assert client.get(f"/api/progress/units/{unit.id}").status_code == 200

    as_profile(client, owner, pin_verified_at=clock.now_iso())
    hide(client, member, ["fake"])
    as_profile(client, member)
    base = f"/api/progress/units/{unit.id}"
    probes = [
        client.get(base),
        client.put(
            base,
            json={
                "base_revision": 0,
                "locator": {"type": "pages", "page_index": 0, "page_count": 3},
                "fraction": 0.1,
                "client_id": "c1",
            },
        ),
        client.post(f"{base}/read", json={"read": True}),
        client.get(f"/api/progress/works/{work.id}"),
        client.patch(f"/api/shelf/{work.id}", json={"is_favorite": True}),
    ]
    assert [r.status_code for r in probes] == [404] * 5, [r.text for r in probes]
    assert all(r.json()["code"] == "NOT_FOUND" for r in probes)

    as_profile(client, owner, pin_verified_at=clock.now_iso())
    hide(client, member, [])
    as_profile(client, member)
    assert client.get(base).status_code == 200
    assert client.patch(f"/api/shelf/{work.id}", json={"is_favorite": True}).status_code == 200


def test_every_registered_source_can_be_hidden() -> None:
    """There are more sources than the old cap of 32: only unknown ids may be refused."""
    from oneshelf.api.schemas import HiddenSources

    ids = [f"site-{i}" for i in range(120)]
    assert HiddenSources(source_ids=ids).source_ids == ids
