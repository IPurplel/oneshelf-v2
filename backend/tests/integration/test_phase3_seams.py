"""P3-8 integration seams: the phase-3 packages wired together in ``create_app`` (each test names a gap that only
shows once every branch is merged)."""

from __future__ import annotations

import importlib
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.api import schemas
from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.core import clock, errors
from oneshelf.core.diskcache import DiskCache
from oneshelf.core.memcache import MemCache
from oneshelf.db.connection import connect
from oneshelf.files import backup as backup_mod
from oneshelf.files import jobs_repo
from oneshelf.files.cbz import ComicInfo
from oneshelf.files.storage import StorageRoots
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader.pdf_types import FakePdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories

build: Any = importlib.import_module("tests.fixtures.import.build")
AsProfile = Callable[..., str]
PNG = Path(__file__).parents[1].joinpath("fixtures/images/valid.png").read_bytes()


def _start(config: Config) -> Any:
    app = create_app(config, registry=SimpleRegistry([FakeAdapter()]), pdf_renderer=FakePdfRenderer())
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))


def _wait(config: Config, job_id: str, states: tuple[str, ...] = ("done", "failed", "cancelled")) -> Any:
    conn = connect(config.db_path)
    try:
        job = None
        for _ in range(200):
            job = jobs_repo.get(conn, job_id)
            if job is not None and job.state in states:
                return job
            time.sleep(0.05)
        raise AssertionError(job)
    finally:
        conn.close()


# ---- lifespan wiring --------------------------------------------------------------------------------------
def test_the_lifespan_publishes_every_phase3_service(client: TestClient) -> None:
    state = client.app.state  # type: ignore[attr-defined]
    for name in ("content_store", "import_worker", "download_engine", "backup_scheduler", "storage_roots"):
        assert getattr(state, name) is not None, name
    assert state.fetcher.local_pages is not None  # attach_local ran: INV-11 readers can open local files


def test_warm_up_gets_the_local_index_and_pages(config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    import oneshelf.reader.warm as warm

    seen: dict[str, Any] = {}

    def fake_warm(db_path: Path, caches: Any, **kw: Any) -> Any:
        seen.update(kw)
        import threading

        t = threading.Thread(target=lambda: None)
        t.start()
        return t

    monkeypatch.setattr(warm, "warm_on_start", fake_warm)
    with _start(config) as c:
        assert seen["local_index"] is c.app.state.local_index  # type: ignore[attr-defined]
        assert seen["local_pages"] is c.app.state.fetcher.local_pages  # type: ignore[attr-defined]


def test_the_data_root_guard_keeps_the_app_not_ready(tmp_path: Path) -> None:
    """A fresh database next to another install's content disk must never serve as an empty library."""
    old = Config(data_dir=tmp_path / "old", content_dir_override=tmp_path / "disk" / "content")
    with _start(old) as c:
        c.app.state.storage_roots.ensure_marker("content")  # type: ignore[attr-defined]
    fresh = Config(data_dir=tmp_path / "new", content_dir_override=old.content_dir)
    with _start(fresh) as c:
        r = c.get("/api/ready")
        assert r.status_code == 503 and r.json()["ready"] is False
        assert c.app.state.storage_roots.blocked_reason is not None  # type: ignore[attr-defined]


# ---- the backup root is adopted on first use -------------------------------------------------------------
def test_the_first_backup_writes_the_backup_marker(config: Config, client: TestClient) -> None:
    conn = connect(config.db_path)
    try:
        roots = StorageRoots.open(config, conn)
        assert roots.status("backup").state == "unadopted"
        item = backup_mod.run_backup(config, roots)
        assert item.verified
        assert (config.backup_dir / defaults.ROOT_MARKER_NAME).is_file()
        assert roots.status("backup").state == "ok"
    finally:
        conn.close()


# ---- an unavailable cache root switches the disk tier off ------------------------------------------------
def test_a_disabled_disk_cache_serves_ram_only_and_writes_nothing(tmp_path: Path) -> None:
    mem = MemCache(1 << 20)
    cache = DiskCache(tmp_path / "c", 1 << 20, mem=mem, ns="pages")
    cache.put_bytes("a", PNG, "image/png")
    cache.set_disk_enabled(False)
    assert cache.get("a") is not None  # RAM hit still served
    cache.put_bytes("b", PNG, "image/png")  # RAM only
    assert cache.get("b") is not None
    mem.discard("pages", "a")
    mem.discard("pages", "b")
    assert cache.get("a") is None and cache.get("b") is None  # nothing was read from or written to disk
    assert cache.contains("a") is False
    cache.set_disk_enabled(True)
    assert cache.get("a") is not None  # the disk copy written before the outage is back


def test_the_app_turns_the_disk_caches_off_while_the_cache_root_is_unavailable(config: Config) -> None:
    with _start(config) as c:
        app = c.app
        roots = app.state.storage_roots  # type: ignore[attr-defined]
        caches = app.state.caches  # type: ignore[attr-defined]
        assert all(d.disk_enabled for d in caches.disk_caches())
        marker = config.cache_dir / defaults.ROOT_MARKER_NAME
        saved = marker.read_text()
        marker.unlink()  # the disk behind /cache was swapped or unmounted
        roots.recheck()
        assert roots.status("cache").state == "unavailable"
        assert not any(d.disk_enabled for d in caches.disk_caches())
        marker.write_text(saved)  # the right disk is back
        roots.recheck()
        assert all(d.disk_enabled for d in caches.disk_caches())


# ---- contracts --------------------------------------------------------------------------------------------
def test_new_constants_live_in_defaults() -> None:
    assert defaults.BACKUP_MAX_STEPPED_RESTARTS == 2
    assert min(defaults.COVER_DISPLAY_PX) >= 200
    assert not hasattr(backup_mod, "_MAX_STEPPED_RESTARTS")


def test_backup_running_is_its_own_error_code() -> None:
    e = errors.backup_running()
    assert (e.status, e.code) == (409, "BACKUP_RUNNING")
    assert "BACKUP_RUNNING" in schemas.ErrorCode.__args__  # type: ignore[attr-defined]


def test_the_settings_patch_schema_carries_auto_download() -> None:
    p = schemas.ProfileSettingsPatch.model_validate({"auto_download": {"next_units": 2}})
    assert p.auto_download is not None and p.auto_download.next_units == 2
    with pytest.raises(ValueError):
        schemas.ProfileSettingsPatch.model_validate({"auto_download": {"next_units": 99}})


def test_file_job_has_a_requester_name_for_the_owner_only(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    _, _, units = factories.seed_fake(conn, "fake-manga")
    household = importlib.import_module("oneshelf.files.household_repo")
    household.put_files_settings(conn, household.FilesSettings(downloads_paused=True))
    as_profile(client, member)
    r = client.post("/api/files/downloads", json={"unit_ids": [units[0].id]})
    assert r.json()["created"][0]["requested_by_name"] is None  # a member never sees names
    assert client.get("/api/files/jobs").json()["jobs"][0]["requested_by_name"] is None
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    jobs = client.get("/api/files/jobs").json()["jobs"]
    assert [j["requested_by_name"] for j in jobs] == [member.name]


def test_a_second_backup_request_is_backup_running(
    client: TestClient, owner: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    sched = client.app.state.backup_scheduler  # type: ignore[attr-defined]
    sched.run_now = lambda: False
    r = client.post("/api/backups")
    assert r.status_code == 409 and r.json()["code"] == "BACKUP_RUNNING"


# ---- startup recovery: imports are not download jobs ------------------------------------------------------
def test_an_interrupted_upload_ends_failed_and_a_complete_one_is_resumed(tmp_path: Path) -> None:
    config = Config(data_dir=tmp_path / "data", content_dir_override=tmp_path / "content")
    data = build.cbz(2)
    with _start(config) as c:
        store = c.app.state.content_store  # type: ignore[attr-defined]
        conn = connect(config.db_path)
        try:
            owner = factories.make_profile(conn, name="O", is_owner=True)
            half = jobs_repo.insert_import(
                conn, owner.id, {"name": "half.cbz", "type": "cbz", "size": len(data)}
            )
            jobs_repo.transition(conn, half.id, "running")
            (store.staging_dir(half.id) / "upload.part").write_bytes(data[: len(data) // 2])
            whole = jobs_repo.insert_import(
                conn, owner.id, {"name": "whole.cbz", "type": "cbz", "size": len(data)}
            )
            jobs_repo.transition(conn, whole.id, "running")
            (store.staging_dir(whole.id) / "upload.part").write_bytes(data)
        finally:
            conn.close()
    with _start(config):  # restart on the same dirs
        failed = _wait(config, half.id)
        assert failed.state == "failed" and failed.error_code == "IMPORT_INVALID"
        assert _wait(config, whole.id).state == "done"
    assert not (config.content_dir / "staging" / half.id).exists()


# ---- deleting an imported file --------------------------------------------------------------------------
@pytest.fixture
def owner_client(client: TestClient, owner: ProfileRow, as_profile: AsProfile) -> TestClient:
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    return client


def _import(c: TestClient, config: Config, name: str = "a.cbz", **params: str) -> Any:
    data = build.cbz(2, info=ComicInfo(series="Mine", number="1", language_iso="en"))
    r = c.put("/api/files/imports", params={"name": name, **params}, content=data)
    assert r.status_code == 202, r.text
    job = _wait(config, r.json()["id"])
    assert job.state == "done", job
    return job


def _count(conn: Any, sql: str, *a: Any) -> int:
    return int(conn.execute(sql, a).fetchone()[0])


def test_deleting_an_unreferenced_imported_file_removes_its_unit_and_title(
    owner_client: TestClient, config: Config, conn: Any
) -> None:
    job = _import(owner_client, config)
    app = owner_client.app
    assert app.state.local_titles.search("mine", ["en"])  # type: ignore[attr-defined]
    assert owner_client.delete(f"/api/files/units/{job.unit_id}").status_code == 204
    assert _count(conn, "SELECT count(*) FROM units WHERE id = ?", job.unit_id) == 0
    assert _count(conn, "SELECT count(*) FROM tracks WHERE source_id = 'local'") == 0
    assert _count(conn, "SELECT count(*) FROM works WHERE id NOT IN (SELECT work_id FROM tracks)") == 0
    assert not app.state.local_titles.search("mine", ["en"])  # type: ignore[attr-defined]
    assert _count(conn, "SELECT count(*) FROM local_files") == 0


def test_deleting_an_imported_file_never_touches_shelf_or_progress(
    owner_client: TestClient, config: Config, conn: Any, owner: ProfileRow
) -> None:
    """INV-10: rows a profile created survive; the unit and work stay (the file is simply gone)."""
    job = _import(owner_client, config)
    work_id = conn.execute(
        "SELECT t.work_id FROM units u JOIN tracks t ON t.id = u.track_id WHERE u.id = ?", (job.unit_id,)
    ).fetchone()[0]
    now = clock.now_iso()
    conn.execute(
        "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
        (owner.id, work_id, now, now),
    )
    conn.execute(
        "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at)"
        " VALUES (?,?,?,?,1,?)",
        (owner.id, job.unit_id, work_id, "read", now),
    )
    assert owner_client.delete(f"/api/files/works/{work_id}").status_code == 200
    assert _count(conn, "SELECT count(*) FROM shelf_entries") == 1
    assert _count(conn, "SELECT count(*) FROM reading_state") == 1
    assert _count(conn, "SELECT count(*) FROM units WHERE id = ?", job.unit_id) == 1
    assert _count(conn, "SELECT count(*) FROM local_files") == 0
    assert owner_client.app.state.local_titles.search("mine", ["en"])  # type: ignore[attr-defined]


# ---- cancelling an import job -----------------------------------------------------------------------------
def test_the_owner_cancels_a_queued_import_and_its_staging_goes(
    owner_client: TestClient, config: Config, conn: Any, owner: ProfileRow
) -> None:
    store = owner_client.app.state.content_store  # type: ignore[attr-defined]
    owner_client.app.state.import_worker.stop()  # type: ignore[attr-defined]
    job = jobs_repo.insert_import(conn, owner.id, {"name": "a.cbz", "type": "cbz", "size": 4})
    (store.staging_dir(job.id) / "upload.part").write_bytes(b"PK\x03\x04")
    r = owner_client.post(f"/api/files/jobs/{job.id}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled" and r.json()["kind"] == "import"
    assert not (config.content_dir / "staging" / job.id).exists()
    assert owner_client.post(f"/api/files/jobs/{job.id}/retry").status_code == 404  # nothing left to retry


def test_a_running_import_cannot_be_cancelled_and_a_member_gets_404(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    client.app.state.import_worker.stop()  # type: ignore[attr-defined]
    job = jobs_repo.insert_import(conn, owner.id, {"name": "a.cbz", "type": "cbz", "size": 4})
    jobs_repo.transition(conn, job.id, "running")
    as_profile(client, member)
    assert client.post(f"/api/files/jobs/{job.id}/cancel").status_code == 404
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    r = client.post(f"/api/files/jobs/{job.id}/cancel")
    assert r.status_code == 409 and r.json()["code"] == "VALIDATION_FAILED"
