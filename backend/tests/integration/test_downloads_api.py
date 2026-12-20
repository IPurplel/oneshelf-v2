"""E46-E49: the download queue API. Members see and cancel only their own jobs; another member's job is a 404."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.files import household_repo, jobs_repo
from oneshelf.files.household_repo import FilesSettings
from oneshelf.files.types import LocalFile
from oneshelf.profiles.models import ProfileRow
from tests import factories


@pytest.fixture
def manga(conn: Any) -> list[str]:
    _, _, units = factories.seed_fake(conn, "fake-manga")  # 5 units; fm-3 is external
    return [u.id for u in units]


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> TestClient:
    as_profile(client, member)
    return client


def _post(c: TestClient, **body: Any) -> Any:
    return c.post("/api/files/downloads", json=body)


def test_e47_by_unit_ids_creates_jobs_and_lists_skips(me: TestClient, manga: list[str], conn: Any) -> None:
    r = _post(me, unit_ids=[manga[0], manga[3], "no-such-unit", manga[0]])
    assert r.status_code == 200, r.text
    body = r.json()
    assert [j["unit_id"] for j in body["created"]] == [manga[0]]
    job = body["created"][0]
    assert job["state"] == "queued" and job["mine"] is True and job["kind"] == "download"
    assert (
        job["work_title"] == "Fake Manga" and job["source_id"] == "fake" and job["unit_label"] == "Chapter 1"
    )
    skips = {(s["unit_id"], s["reason"]) for s in body["skipped"]}
    assert (manga[3], "not_readable") in skips and ("no-such-unit", "not_readable") in skips
    again = _post(me, unit_ids=[manga[0], manga[1]]).json()
    assert [j["unit_id"] for j in again["created"]] == [manga[1]]
    assert again["skipped"] == [{"unit_id": manga[0], "reason": "queued"}]


def test_e47_skips_units_that_are_already_local(me: TestClient, manga: list[str]) -> None:
    me.app.state.local_index.put(  # type: ignore[attr-defined]
        LocalFile(manga[0], "library/x.cbz", "cbz", 1, "0" * 64, (), None, "download", "t")
    )
    body = _post(me, unit_ids=[manga[0], manga[1]]).json()
    assert [s["reason"] for s in body["skipped"]] == ["already_local"]
    assert [j["unit_id"] for j in body["created"]] == [manga[1]]


def test_e47_by_track_all_and_unread(me: TestClient, manga: list[str], conn: Any, member: ProfileRow) -> None:
    track_id = conn.execute("SELECT track_id FROM units WHERE id = ?", (manga[0],)).fetchone()[0]
    work_id = conn.execute("SELECT work_id FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    conn.execute(
        "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at) VALUES (?,?,?,?,?,?)",
        (member.id, manga[0], work_id, "read", 1, clock.now_iso()),
    )
    unread = _post(me, track_id=track_id, scope="unread").json()
    assert [j["unit_id"] for j in unread["created"]] == [manga[1], manga[2], manga[4]]
    assert [(s["unit_id"], s["reason"]) for s in unread["skipped"]] == [(manga[3], "not_readable")]
    everything = _post(me, track_id=track_id).json()
    assert [j["unit_id"] for j in everything["created"]] == [manga[0]]  # the rest are already queued
    assert {s["reason"] for s in everything["skipped"]} == {"queued", "not_readable"}


def test_e47_needs_exactly_one_of_unit_ids_and_track_id(me: TestClient, manga: list[str]) -> None:
    assert _post(me).status_code == 422
    assert _post(me, unit_ids=[manga[0]], track_id="x").status_code == 422
    assert _post(me, unit_ids=[]).status_code == 422
    assert _post(me, unit_ids=[f"u{i}" for i in range(501)]).status_code == 422


def test_e47_unknown_or_hidden_track_is_404(
    me: TestClient, manga: list[str], conn: Any, member: ProfileRow
) -> None:
    assert _post(me, track_id="nope").status_code == 404
    track_id = conn.execute("SELECT track_id FROM units WHERE id = ?", (manga[0],)).fetchone()[0]
    conn.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (member.id, "hidden_sources", json.dumps({"source_ids": ["fake"]}), clock.now_iso()),
    )
    assert _post(me, track_id=track_id).status_code == 404


def test_not_downloadable_when_every_unit_is_skipped_for_policy(
    me: TestClient, manga: list[str], conn: Any
) -> None:
    household_repo.put_files_settings(conn, FilesSettings(source_downloads={"fake": False}))
    r = _post(me, unit_ids=[manga[0], manga[1]])
    assert r.status_code == 409 and r.json()["code"] == "NOT_DOWNLOADABLE"
    mixed = _post(
        me, unit_ids=[manga[0], "no-such-unit"]
    )  # one policy skip + one not_readable: not all policy
    assert mixed.status_code == 200 and mixed.json()["created"] == []


def test_a_member_sees_only_their_own_jobs_in_e46(
    client: TestClient, conn: Any, manga: list[str], as_profile: Callable[..., str]
) -> None:
    a, b = factories.make_profile(conn, name="A"), factories.make_profile(conn, name="B")
    as_profile(client, a)
    _post(client, unit_ids=[manga[0]])
    as_profile(client, b)
    _post(client, unit_ids=[manga[1]])
    jobs = client.get("/api/files/jobs?scope=active").json()
    assert [j["unit_id"] for j in jobs["jobs"]] == [manga[1]] and jobs["jobs"][0]["mine"] is True
    assert jobs["paused"] is False
    assert client.get("/api/files/jobs?scope=finished").json()["jobs"] == []


def test_the_owner_sees_every_job(
    client: TestClient,
    conn: Any,
    manga: list[str],
    member: ProfileRow,
    owner: ProfileRow,
    as_profile: Callable[..., str],
) -> None:
    as_profile(client, member)
    _post(client, unit_ids=[manga[0]])
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    _post(client, unit_ids=[manga[1]])
    jobs = client.get("/api/files/jobs").json()["jobs"]
    assert [(j["unit_id"], j["mine"]) for j in jobs] == [(manga[0], False), (manga[1], True)]


def test_a_job_of_a_work_hidden_for_the_viewer_is_omitted(
    me: TestClient, conn: Any, manga: list[str], member: ProfileRow
) -> None:
    _post(me, unit_ids=[manga[0]])
    assert len(me.get("/api/files/jobs").json()["jobs"]) == 1
    conn.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (member.id, "hidden_sources", json.dumps({"source_ids": ["fake"]}), clock.now_iso()),
    )
    assert me.get("/api/files/jobs").json()["jobs"] == []  # P-9


def test_e46_reports_the_household_pause_and_validates_scope(me: TestClient, conn: Any) -> None:
    household_repo.put_files_settings(conn, FilesSettings(downloads_paused=True))
    assert me.get("/api/files/jobs").json()["paused"] is True
    assert me.get("/api/files/jobs?scope=nonsense").status_code == 422


def test_finished_scope_lists_done_failed_and_cancelled(me: TestClient, conn: Any, manga: list[str]) -> None:
    created = _post(me, unit_ids=manga[:3]).json()["created"]
    jobs_repo.transition(conn, created[0]["id"], "done")
    jobs_repo.transition(conn, created[1]["id"], "failed", error_code="NOT_FOUND")
    done = {j["id"]: j for j in me.get("/api/files/jobs?scope=finished").json()["jobs"]}
    assert (
        set(done) == {created[0]["id"], created[1]["id"]}
        and done[created[1]["id"]]["error_code"] == "NOT_FOUND"
    )
    assert [j["id"] for j in me.get("/api/files/jobs?scope=active").json()["jobs"]] == [created[2]["id"]]


def test_e48_cancel_own_job_and_404_for_another_members(
    client: TestClient, conn: Any, manga: list[str], as_profile: Callable[..., str]
) -> None:
    # the real engine runs inside the app now: pause the household so the job stays queued for the assertion
    household_repo.put_files_settings(conn, FilesSettings(downloads_paused=True))
    a, b = factories.make_profile(conn, name="A"), factories.make_profile(conn, name="B")
    as_profile(client, a)
    job = _post(client, unit_ids=[manga[0]]).json()["created"][0]
    as_profile(client, b)
    assert client.post(f"/api/files/jobs/{job['id']}/cancel").status_code == 404
    assert jobs_repo.get(conn, job["id"]).state == "queued"  # type: ignore[union-attr]
    as_profile(client, a)
    r = client.post(f"/api/files/jobs/{job['id']}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled"
    assert client.post("/api/files/jobs/unknown/cancel").status_code == 404


def test_e48_the_owner_can_cancel_any_job(
    client: TestClient,
    conn: Any,
    manga: list[str],
    member: ProfileRow,
    owner: ProfileRow,
    as_profile: Callable[..., str],
) -> None:
    as_profile(client, member)
    job = _post(client, unit_ids=[manga[0]]).json()["created"][0]
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    r = client.post(f"/api/files/jobs/{job['id']}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled" and r.json()["mine"] is False


def test_e49_retry_only_failed_or_cancelled(
    client: TestClient, conn: Any, manga: list[str], as_profile: Callable[..., str]
) -> None:
    # the real engine runs inside the app: pause the household so no worker claims the job while the test moves
    # its state by hand (an unpaused worker runs it queued -> running -> done, and retry of a done job is 409)
    household_repo.put_files_settings(conn, FilesSettings(downloads_paused=True))
    a, b = factories.make_profile(conn, name="A"), factories.make_profile(conn, name="B")
    as_profile(client, a)
    job = _post(client, unit_ids=[manga[0]]).json()["created"][0]
    retry = f"/api/files/jobs/{job['id']}/retry"
    r = client.post(retry)
    assert r.status_code == 409 and r.json()["code"] == "VALIDATION_FAILED"  # still queued
    jobs_repo.transition(conn, job["id"], "failed", error_code="NOT_FOUND", attempts=3)
    as_profile(client, b)
    assert client.post(retry).status_code == 404
    as_profile(client, a)
    r = client.post(retry)
    assert r.status_code == 200
    assert (r.json()["state"], r.json()["attempts"], r.json()["error_code"]) == ("queued", 0, None)


def test_e49_retry_conflicts_with_a_newer_active_job_for_the_unit(
    me: TestClient, conn: Any, manga: list[str]
) -> None:
    household_repo.put_files_settings(conn, FilesSettings(downloads_paused=True))  # no worker may run `first`
    first = _post(me, unit_ids=[manga[0]]).json()["created"][0]
    me.post(f"/api/files/jobs/{first['id']}/cancel")
    _post(me, unit_ids=[manga[0]])  # a new active job for the same unit
    r = me.post(f"/api/files/jobs/{first['id']}/retry")
    assert r.status_code == 409 and r.json()["code"] == "VALIDATION_FAILED"


def test_the_endpoints_need_a_profile(client: TestClient) -> None:
    assert client.get("/api/files/jobs").status_code in (401, 409)
    assert client.post("/api/files/downloads", json={"unit_ids": ["x"]}).status_code in (401, 409)


# ---- fix round B ---------------------------------------------------------------------------------------------
def test_e46_carries_unit_number_volume_and_title(me: TestClient, manga: list[str]) -> None:
    _post(me, unit_ids=[manga[0]])
    job = me.get("/api/files/jobs").json()["jobs"][0]
    assert job["unit_number"] == "1" and job["unit_title"] == "Chapter 1" and job["unit_volume"] is None


def test_e46_import_title_is_the_stem_without_extension(
    client: TestClient, conn: Any, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    jobs_repo.insert_import(conn, owner.id, {"name": "هجوم العمالقة 3.cbz", "type": "cbz", "size": 5})
    jobs_repo.insert_import(conn, owner.id, {"name": "no extension at all", "type": "cbz", "size": 5})
    titles = [j["work_title"] for j in client.get("/api/files/jobs").json()["jobs"]]
    assert titles == ["هجوم العمالقة 3", "no extension at all"]


def test_e46_failed_import_exposes_its_reason(
    client: TestClient, conn: Any, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    job = jobs_repo.insert_import(conn, owner.id, {"name": "a.cbz", "type": "cbz", "size": 5})
    jobs_repo.transition(conn, job.id, "failed", error_code="IMPORT_INVALID", error_reason="no_images")
    got = client.get("/api/files/jobs?scope=finished").json()["jobs"][0]
    assert got["error_code"] == "IMPORT_INVALID" and got["error_reason"] == "no_images"


def test_retry_of_an_import_stays_404(
    client: TestClient, conn: Any, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    job = jobs_repo.insert_import(conn, owner.id, {"name": "a.cbz", "type": "cbz", "size": 5})
    jobs_repo.transition(conn, job.id, "failed", error_code="IMPORT_INVALID", error_reason="no_images")
    assert client.post(f"/api/files/jobs/{job.id}/retry").status_code == 404


def test_download_all_is_one_commit(
    me: TestClient, manga: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """S5: every job insert of one E47 request runs inside the same open transaction (one fsync, not N)."""
    inside: list[bool] = []
    real = jobs_repo.insert_download

    def spy(conn: Any, unit_id: str, requested_by: str | None) -> Any:
        inside.append(bool(conn.in_transaction))
        return real(conn, unit_id, requested_by)

    monkeypatch.setattr(jobs_repo, "insert_download", spy)
    r = _post(me, unit_ids=[manga[0], manga[1], manga[2], manga[4]])
    assert r.status_code == 200 and len(r.json()["created"]) >= 2
    assert inside and all(inside)
