"""The owner's monitoring page and the limits per account (ARCHITECTURE 4.7)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.files import jobs_repo, limits, limits_repo
from oneshelf.settings import defaults
from tests import factories
from tests.integration.test_accounts_api import (  # noqa: F401  (fixtures)
    Account,
    Browser,
    World,
    add,
    browser,
    sign_in,
    world,
)

GIB = defaults.GiB


@pytest.fixture(autouse=True)
def quiet_engine(client: TestClient) -> None:
    client.app.state.download_engine.pause()  # type: ignore[attr-defined]


@pytest.fixture
def manga(conn: Any) -> list[str]:
    _, _, units = factories.seed_fake(conn, "fake-long")
    return [u.id for u in units]


def unlock(c: TestClient, pin: str) -> None:
    r = c.post("/api/monitor/unlock", json={"pin": pin})
    assert r.status_code == 204, r.text


def put_limits(c: TestClient, account_id: str, **change: Any) -> Any:
    body = {"storage_gib": None, "downloads_blocked": False, "suspended": False}
    return c.put(f"/api/monitor/accounts/{account_id}", json={**body, **change})


def row(c: TestClient, account_id: str) -> dict[str, Any]:
    r = c.get("/api/monitor")
    assert r.status_code == 200, r.text
    found: dict[str, Any] = next(a for a in r.json()["accounts"] if a["id"] == account_id)
    return found


def saved(conn: Any, unit_id: str, account_id: str | None, size: int, *, at: str | None = None) -> None:
    conn.execute(
        "INSERT INTO local_files(unit_id, rel_path, format, size_bytes, sha256, page_count, origin, created_at)"
        " VALUES (?,?,'cbz',?,?,1,'download',?)",
        (unit_id, f"library/{unit_id}.cbz", size, "0" * 64, at or clock.now_iso()),
    )
    conn.execute("INSERT INTO download_accounts(unit_id, account_id) VALUES (?,?)", (unit_id, account_id))


def download(c: TestClient, *unit_ids: str) -> Any:
    return c.post("/api/files/downloads", json={"unit_ids": list(unit_ids)})


# ---- who may open it --------------------------------------------------------------------------------
ROUTES = [
    ("GET", "/api/monitor", None),
    ("PUT", "/api/monitor/defaults", {"storage_gib": 1, "others_total_gib": 1}),
    ("PUT", "/api/monitor/accounts/x", {"downloads_blocked": False, "suspended": False}),
    ("POST", "/api/monitor/accounts/x/cancel-downloads", None),
    ("POST", "/api/monitor/accounts/x/delete-files", None),
    ("POST", "/api/monitor/deleted-accounts/delete-files", None),
]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_for_everyone_else_the_page_does_not_exist(world: World, method: str, path: str, body: Any) -> None:  # noqa: F811
    r = world.friend_browser.request(method, path, json=body)
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert world.friend_browser.post("/api/monitor/unlock", json={"pin": "123456"}).status_code == 404


@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_the_owner_types_the_pin_again_to_open_it(world: World, method: str, path: str, body: Any) -> None:  # noqa: F811
    r = world.owner_browser.request(method, path, json=body)
    assert r.status_code == 401 and r.json()["code"] == "MONITOR_LOCKED"


def test_a_wrong_pin_is_counted_and_does_not_open_it(world: World) -> None:  # noqa: F811
    wrong = "0" * 8 if world.owner_pin != "0" * 8 else "1" * 8
    r = world.owner_browser.post("/api/monitor/unlock", json={"pin": wrong})
    assert r.status_code == 401 and r.json()["code"] == "PIN_INVALID" and r.json()["attempts_left"] >= 1
    assert world.owner_browser.get("/api/monitor").status_code == 401


def test_it_locks_again_by_itself_however_busy_the_page_is(
    world: World,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unlock(world.owner_browser, world.owner_pin)
    start = clock.now()
    for minutes in range(1, 15, 2):
        monkeypatch.setattr(clock, "now", lambda m=minutes: start + timedelta(minutes=m))
        assert world.owner_browser.get("/api/monitor").status_code == 200
    monkeypatch.setattr(clock, "now", lambda: start + timedelta(seconds=defaults.MONITOR_UNLOCK_S + 1))
    assert world.owner_browser.get("/api/monitor").json()["code"] == "MONITOR_LOCKED"


def test_the_lock_button_and_leaving_the_profile_close_it(world: World) -> None:  # noqa: F811
    o = world.owner_browser
    unlock(o, world.owner_pin)
    assert o.post("/api/monitor/lock").status_code == 204
    assert o.get("/api/monitor").status_code == 401
    unlock(o, world.owner_pin)
    assert o.delete("/api/session").status_code == 204
    r = o.put("/api/session", json={"profile_id": world.owner.id, "pin": world.owner_pin})
    assert r.status_code == 200
    assert o.get("/api/monitor").json()["code"] == "MONITOR_LOCKED"


# ---- what it shows ----------------------------------------------------------------------------------
def test_a_friends_family_is_one_nameless_row_with_the_friend(
    world: World,  # noqa: F811
    conn: Any,
    manga: list[str],
) -> None:
    saved(conn, manga[0], world.friend.id, 3 * GIB)
    jobs_repo.insert_download(conn, manga[1], world.child.id)
    unlock(world.owner_browser, world.owner_pin)
    r = world.owner_browser.get("/api/monitor")
    ids = [a["id"] for a in r.json()["accounts"]]
    assert set(ids) == {world.owner.id, world.brother.id, world.friend.id}
    assert world.child.id not in r.text and world.child.username not in r.text.lower()
    friend = row(world.owner_browser, world.friend.id)
    assert friend["added_people"] == 1 and friend["used_bytes"] == 3 * GIB and friend["files"] == 1
    assert friend["downloads_24h"] == 2 and friend["active_downloads"] == 1  # one saved, one waiting
    assert friend["devices"] == 1 and friend["last_active_at"] is not None


def test_it_never_says_what_anyone_reads(world: World, conn: Any, manga: list[str]) -> None:  # noqa: F811
    saved(conn, manga[0], world.brother.id, GIB)
    unlock(world.owner_browser, world.owner_pin)
    text = world.owner_browser.get("/api/monitor").text
    assert "Fake Long" not in text and manga[0] not in text and "fake" not in text


def test_the_summary_counts_the_disk_and_everyone_else(world: World, conn: Any, manga: list[str]) -> None:  # noqa: F811
    saved(conn, manga[0], world.owner.id, 5 * GIB)
    saved(conn, manga[1], world.brother.id, 2 * GIB)
    saved(conn, manga[2], None, GIB)  # a deleted account
    unlock(world.owner_browser, world.owner_pin)
    body = world.owner_browser.get("/api/monitor").json()
    assert body["saved_bytes"] == 8 * GIB and body["others_bytes"] == 3 * GIB
    assert body["deleted_accounts"] == {"files": 1, "bytes": GIB}
    assert body["disk_total_bytes"] > 0 and body["disk_free_bytes"] > 0
    assert defaults.ACCOUNT_STORAGE_GIB_DEFAULT == 10  # the owner, 2026-12-24
    assert body["defaults"] == {
        "storage_gib": defaults.ACCOUNT_STORAGE_GIB_DEFAULT,
        "others_total_gib": defaults.OTHERS_TOTAL_GIB_DEFAULT,
    }


# ---- limits ---------------------------------------------------------------------------------------------
def test_the_whole_space_may_be_used_at_once_whatever_was_saved_today(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    conn: Any,
    manga: list[str],
) -> None:
    """No limit on the number of downloads or on time, even where an older version stored one."""
    conn.execute(
        "INSERT INTO household_settings(key, value_json, updated_at) VALUES ('account_limits', ?, ?)",
        ('{"storage_gib": 10, "downloads_per_day": 1, "others_total_gib": 200}', clock.now_iso()),
    )
    conn.execute(
        "INSERT INTO account_limits(profile_id, downloads_per_day, updated_at) VALUES (?, 1, ?)",
        (world.brother.id, clock.now_iso()),
    )
    saved(conn, manga[0], world.brother.id, 9 * GIB)
    b = browser()
    sign_in(b, world.brother)
    body = download(b, *manga[1:60]).json()
    assert len(body["created"]) == 59 and body["skipped"] == []


def test_a_new_account_and_its_family_share_the_general_space(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    conn: Any,
    manga: list[str],
) -> None:
    unlock(world.owner_browser, world.owner_pin)
    r = world.owner_browser.put("/api/monitor/defaults", json={"storage_gib": 5, "others_total_gib": 50})
    assert r.status_code == 200, r.text
    saved(conn, manga[0], world.friend.id, 5 * GIB, at=clock.to_iso(clock.now() - timedelta(days=40)))
    kid = browser()
    sign_in(kid, world.child)
    for b in (kid, world.friend_browser):
        r = download(b, manga[1])
        assert r.status_code == 409 and r.json()["code"] == "STORAGE_LIMIT"


def test_a_full_account_cannot_download_and_the_owner_always_can(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    conn: Any,
    manga: list[str],
) -> None:
    unlock(world.owner_browser, world.owner_pin)
    assert put_limits(world.owner_browser, world.brother.id, storage_gib=1).status_code == 200
    saved(conn, manga[0], world.brother.id, GIB)
    b = browser()
    sign_in(b, world.brother)
    r = download(b, manga[1])
    assert r.status_code == 409 and r.json()["code"] == "STORAGE_LIMIT"
    saved(conn, manga[2], world.owner.id, 900 * GIB)
    assert len(download(world.owner_browser, manga[1]).json()["created"]) == 1


def test_the_shared_ceiling_stops_many_small_accounts(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    conn: Any,
    manga: list[str],
) -> None:
    unlock(world.owner_browser, world.owner_pin)
    world.owner_browser.put("/api/monitor/defaults", json={"storage_gib": 5, "others_total_gib": 4})
    saved(conn, manga[0], None, 4 * GIB)  # filled by accounts that were deleted since
    b = browser()
    sign_in(b, world.brother)
    assert download(b, manga[1]).json()["code"] == "STORAGE_LIMIT"


def test_blocking_downloads_cancels_what_waits_and_refuses_new_ones(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    conn: Any,
    manga: list[str],
) -> None:
    b = browser()
    sign_in(b, world.brother)
    job = download(b, manga[0]).json()["created"][0]["id"]
    mine = download(world.owner_browser, manga[1]).json()["created"][0]["id"]
    unlock(world.owner_browser, world.owner_pin)
    r = put_limits(world.owner_browser, world.brother.id, downloads_blocked=True)
    assert r.status_code == 200 and r.json()["downloads_blocked"] is True
    states = {
        i: conn.execute("SELECT state FROM file_jobs WHERE id = ?", (i,)).fetchone()[0] for i in (job, mine)
    }
    assert states == {job: "cancelled", mine: "queued"}
    assert download(b, manga[0]).json()["code"] == "DOWNLOADS_BLOCKED"
    assert b.post(f"/api/files/jobs/{job}/retry").json()["code"] == "DOWNLOADS_BLOCKED"
    assert b.get("/api/shelf").status_code == 200  # reading goes on


def test_cancel_downloads_without_blocking(world: World, conn: Any, manga: list[str]) -> None:  # noqa: F811
    for unit in manga[:2]:
        jobs_repo.insert_download(conn, unit, world.child.id)
    unlock(world.owner_browser, world.owner_pin)
    r = world.owner_browser.post(f"/api/monitor/accounts/{world.friend.id}/cancel-downloads")
    assert r.status_code == 200 and r.json() == {"cancelled": 2}
    assert row(world.owner_browser, world.friend.id)["active_downloads"] == 0


# ---- suspension ---------------------------------------------------------------------------------------------
def test_a_suspended_account_is_out_at_once_with_its_family_and_loses_nothing(
    world: World,  # noqa: F811
    browser: Browser,  # noqa: F811
    conn: Any,
) -> None:
    kid = browser()
    sign_in(kid, world.child)
    other = browser()
    sign_in(other, world.brother)
    unlock(world.owner_browser, world.owner_pin)
    assert put_limits(world.owner_browser, world.friend.id, suspended=True).status_code == 200
    for b, who in ((world.friend_browser, world.friend), (kid, world.child)):
        assert b.get("/api/shelf").json()["code"] == "PROFILE_REQUIRED"
        assert b.get("/api/session").json()["profile"] is None
        r = b.put("/api/session", json={"profile_id": who.id})
        assert r.status_code == 403 and r.json()["code"] == "ACCOUNT_SUSPENDED"
        r = sign_in(browser(), who)
        assert r.status_code == 403 and r.json()["code"] == "ACCOUNT_SUSPENDED"
        assert sign_in(browser(), who, factories.random_password()).json()["code"] == "SIGN_IN_FAILED"
    assert other.get("/api/shelf").status_code == 200
    assert conn.execute("SELECT count(*) FROM profiles").fetchone()[0] == 4
    assert put_limits(world.owner_browser, world.friend.id).status_code == 200
    assert world.friend_browser.get("/api/shelf").status_code == 200


def test_the_owner_and_people_others_added_cannot_be_limited(world: World) -> None:  # noqa: F811
    unlock(world.owner_browser, world.owner_pin)
    for target in (world.owner.id, world.child.id, "nobody"):
        assert put_limits(world.owner_browser, target, suspended=True).status_code == 404
        assert world.owner_browser.post(f"/api/monitor/accounts/{target}/cancel-downloads").status_code == 404


@pytest.mark.parametrize("bad", [{"storage_gib": -1}, {"storage_gib": 10**7}, {"extra": 1}])
def test_limits_are_validated(world: World, bad: dict[str, Any]) -> None:  # noqa: F811
    unlock(world.owner_browser, world.owner_pin)
    assert put_limits(world.owner_browser, world.brother.id, **bad).status_code == 422


# ---- freeing space ---------------------------------------------------------------------------------------------
def _commit(client: TestClient, conn: Any, unit_id: str, profile_id: str) -> None:
    from hashlib import sha256

    from oneshelf.files.types import StagedFile

    store = client.app.state.content_store  # type: ignore[attr-defined]
    job = jobs_repo.insert_download(conn, unit_id, profile_id)
    assert job is not None
    path = store.staging_dir(job.id) / "unit.cbz"
    path.write_bytes(b"x" * 100)
    store.commit(
        conn,
        StagedFile(path, "cbz", 100, sha256(b"x" * 100).hexdigest(), ("0001.png",), 1),
        unit_id=unit_id,
        target_rel=f"library/{unit_id}.cbz",
        origin="download",
    )
    jobs_repo.transition(conn, job.id, "done")


def test_deleting_an_accounts_files_frees_the_disk_and_keeps_shelf_and_progress(
    world: World,  # noqa: F811
    client: TestClient,
    conn: Any,
    manga: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(defaults, "MONITOR_DELETE_BATCH", 2)
    for unit in manga[:3]:
        _commit(client, conn, unit, world.child.id)
    _commit(client, conn, manga[3], world.brother.id)
    work = conn.execute(
        "SELECT t.work_id FROM units u JOIN tracks t ON t.id = u.track_id WHERE u.id = ?", (manga[0],)
    ).fetchone()[0]
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
        (world.child.id, work, now, now),
    )
    conn.execute(
        "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at) VALUES (?,?,?,'read',1,?)",
        (world.child.id, manga[0], work, now),
    )
    o = world.owner_browser
    unlock(o, world.owner_pin)
    path = f"/api/monitor/accounts/{world.friend.id}/delete-files"
    assert o.post(path).json() == {"deleted": 2, "remaining": 1}
    assert o.post(path).json() == {"deleted": 1, "remaining": 0}
    assert row(o, world.friend.id)["used_bytes"] == 0 and row(o, world.brother.id)["used_bytes"] == 100
    assert conn.execute("SELECT count(*) FROM shelf_entries").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM reading_state").fetchone()[0] == 1


def test_a_deleted_accounts_files_stay_counted_and_can_be_deleted(
    world: World,  # noqa: F811
    client: TestClient,
    conn: Any,
    manga: list[str],
) -> None:
    _commit(client, conn, manga[0], world.brother.id)
    _commit(client, conn, manga[1], world.child.id)
    o = world.owner_browser
    assert world.friend_browser.delete(f"/api/profiles/{world.child.id}").status_code in (204, 401)
    conn.execute("DELETE FROM profiles WHERE id = ?", (world.child.id,))
    assert limits_repo.used(conn, world.friend.id) == (
        1,
        100,
    )  # removing a child does not free the friend's quota
    assert o.delete(f"/api/profiles/{world.brother.id}").status_code == 204
    unlock(o, world.owner_pin)
    assert o.get("/api/monitor").json()["deleted_accounts"] == {"files": 1, "bytes": 100}
    assert o.post("/api/monitor/deleted-accounts/delete-files").json() == {"deleted": 1, "remaining": 0}


def test_limits_work_before_accounts_are_turned_on(
    client: TestClient,
    conn: Any,
    owner_pin: str,
    member: Any,
    as_owner: Callable[[TestClient], str],
    as_profile: Callable[..., str],
) -> None:
    as_owner(client)
    unlock(client, owner_pin)
    assert put_limits(client, member.id, suspended=True).status_code == 200
    as_profile(client, member)
    assert client.get("/api/shelf").json()["code"] == "PROFILE_REQUIRED"
    assert client.put("/api/session", json={"profile_id": member.id}).json()["code"] == "ACCOUNT_SUSPENDED"
    assert limits.refusal(conn, member.id) == "DOWNLOADS_BLOCKED"
