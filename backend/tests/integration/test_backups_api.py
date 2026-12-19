"""P3-5: E55 (file settings) and E56 (backups) over HTTP."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from oneshelf.config import Config
from oneshelf.files import household_repo as hr
from oneshelf.files.scheduler import BackupScheduler
from oneshelf.profiles.models import ProfileRow
from tests.unit.files.fake_roots import FakeRoots


@pytest.fixture
def roots(tmp_path: Path) -> FakeRoots:
    return FakeRoots(tmp_path / "bk")


@pytest.fixture
def scheduler(client: TestClient, config: Config, roots: FakeRoots) -> BackupScheduler:
    sched = BackupScheduler(config, roots)  # type: ignore[arg-type]
    client.app.state.backup_scheduler = sched  # type: ignore[attr-defined]
    return sched


def test_owner_only(
    client: TestClient, scheduler: BackupScheduler, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    assert client.get("/api/backups").status_code == 401 or client.get("/api/backups").status_code == 403
    as_profile(client, member)
    for method, path in (("get", "/api/backups"), ("post", "/api/backups"), ("get", "/api/settings/files")):
        r = getattr(client, method)(path)
        assert r.status_code == 403 and r.json()["code"] == "OWNER_REQUIRED"
    assert client.put("/api/settings/files", json={}).status_code == 403


def test_locked_owner_session_is_refused(
    client: TestClient, scheduler: BackupScheduler, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    as_profile(client, owner)  # no PIN verification
    assert client.get("/api/backups").json()["code"] == "PIN_REQUIRED"


def test_post_starts_a_backup_then_it_is_listed(
    client: TestClient, scheduler: BackupScheduler, as_owner: Callable[..., str]
) -> None:
    as_owner(client)
    first = client.get("/api/backups").json()
    assert first["items"] == [] and first["running"] is False and first["location_state"] == "ok"
    assert first["next_run_at"] is not None and first["last_error_code"] is None
    r = client.post("/api/backups")
    assert r.status_code == 202
    scheduler.join(10)
    listed = client.get("/api/backups").json()
    assert len(listed["items"]) == 1
    item = listed["items"][0]
    assert item["verified"] is True and item["name"].endswith(".db") and item["size_bytes"] > 0


def test_post_while_running_is_409(
    client: TestClient, config: Config, roots: FakeRoots, as_owner: Callable[..., str]
) -> None:
    gate = threading.Event()

    def slow(cfg: Config, rts: object, **_: object):  # type: ignore[no-untyped-def]
        gate.wait(5)
        raise RuntimeError("stop")

    sched = BackupScheduler(config, roots, run=slow)  # type: ignore[arg-type]
    client.app.state.backup_scheduler = sched  # type: ignore[attr-defined]
    as_owner(client)
    assert client.post("/api/backups").status_code == 202
    assert client.get("/api/backups").json()["running"] is True
    r = client.post("/api/backups")
    assert r.status_code == 409 and r.json()["code"] == "VALIDATION_FAILED"
    gate.set()
    sched.join(5)
    assert client.get("/api/backups").json()["last_error_code"] == "INTERNAL"


def test_unavailable_root_is_reported(
    client: TestClient, scheduler: BackupScheduler, roots: FakeRoots, as_owner: Callable[..., str]
) -> None:
    as_owner(client)
    roots.state = "unavailable"
    body = client.get("/api/backups").json()
    assert body["location_state"] == "unavailable" and body["items"] == []
    client.post("/api/backups")
    scheduler.join(5)
    assert client.get("/api/backups").json()["last_error_code"] == "STORAGE_UNAVAILABLE"


def test_settings_round_trip_and_validation(client: TestClient, conn, as_owner: Callable[..., str]) -> None:  # type: ignore[no-untyped-def]
    as_owner(client)
    defaults_body = client.get("/api/settings/files").json()
    assert defaults_body["backup_time"] == "04:30" and defaults_body["keep_daily"] == 7
    body = {
        **defaults_body,
        "backup_time": "03:15",
        "keep_daily": 3,
        "downloads_paused": True,
        "content_min_free_gib": 50,
        "source_downloads": {"noorbook": True, "webtoon": True},
    }
    r = client.put("/api/settings/files", json=body)
    assert r.status_code == 200
    stored = hr.get_files_settings(conn)
    assert (stored.backup_time, stored.keep_daily, stored.downloads_paused) == ("03:15", 3, True)
    assert stored.content_min_free_gib == 50
    assert stored.source_downloads == {"noorbook": True}  # WEBTOON/Tapas are never a setting
    assert client.get("/api/settings/files").json()["backup_time"] == "03:15"
    for bad in (
        {"backup_time": "25:00"},
        {"keep_daily": 0},
        {"keep_weekly": 99},
        {"content_min_free_gib": 0},
        {"nope": 1},
    ):
        assert client.put("/api/settings/files", json={**defaults_body, **bad}).status_code == 422


def test_settings_change_is_seen_by_the_scheduler_without_restart(
    client: TestClient, scheduler: BackupScheduler, as_owner: Callable[..., str]
) -> None:
    as_owner(client)
    before = client.get("/api/backups").json()["next_run_at"]
    body = client.get("/api/settings/files").json()
    body["backup_time"] = "13:37"
    client.put("/api/settings/files", json=body)
    after = client.get("/api/backups").json()["next_run_at"]
    assert after != before
    body["backup_enabled"] = False
    client.put("/api/settings/files", json=body)
    assert client.get("/api/backups").json()["next_run_at"] is None


def test_without_a_scheduler_the_backup_routes_answer_503(
    client: TestClient, as_owner: Callable[..., str]
) -> None:
    as_owner(client)
    client.app.state.backup_scheduler = None  # type: ignore[attr-defined]
    assert client.get("/api/backups").status_code == 503
    assert client.get("/api/settings/files").status_code == 200  # settings do not need the scheduler
