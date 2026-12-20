"""Phase-3 exit (ROADMAP exit criteria 1-4, 6; plan 8), offline, over the whole app with fakes.

* download a pages unit, a fake 3asq-style unit (batched ``fake-long`` chapters) and an EPUB book, make the registry
  raise on every adapter call, and open all three (E29-E33);
* kill the process mid-download (the app is shut down while a job runs), start a new app on the same directories: no
  half file is listed, the job resumes and finishes;
* remove the content marker: units are ``unavailable`` and every row stays; put it back: ``ready``;
* import a CBZ, an EPUB and a PDF and read them; delete their files: shelf and progress stay (INV-10);
* back up, restore into a scratch instance and see both profiles' shelves and progress.
"""

from __future__ import annotations

import importlib
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from oneshelf import cli
from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.files import jobs_repo
from oneshelf.files.cbz import ComicInfo
from oneshelf.reader.pdf_types import FakePdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fixtures.epub import build as epub_build

build: Any = importlib.import_module("tests.fixtures.import.build")


class TripwireRegistry(SimpleRegistry):
    """``info`` keeps working; ``get`` (any adapter call) raises once armed: the source is gone."""

    armed = False

    def get(self, source_id: str):  # type: ignore[no-untyped-def]
        if self.armed:
            raise AssertionError(f"adapter {source_id} was used while the source was unreachable")
        return super().get(source_id)


def home(tmp_path: Path, **kw: Any) -> Config:
    return Config(
        data_dir=tmp_path / "data",
        cache_dir_override=tmp_path / "cache",
        content_dir_override=tmp_path / "content",
        backup_dir_override=tmp_path / "backup",
        ram_cache_bytes=64 * 2**20,
        **kw,
    )


def run(config: Config, registry: SourceRegistry | None = None) -> TestClient:
    app = create_app(config, registry=registry, pdf_renderer=FakePdfRenderer())
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))


def sign_in(c: TestClient, config: Config, name: str, *, owner: bool = False) -> str:
    """Create the profile and a session for it (an owner session is PIN-unlocked); returns the profile id."""
    conn = connect(config.db_path)
    try:
        profile = factories.make_profile(conn, name=name, is_owner=owner)
        token = factories.make_session(conn, profile.id, pin_verified_at=clock.now_iso() if owner else None)
    finally:
        conn.close()
    c.cookies.clear()
    c.cookies.set(SESSION_COOKIE, token)
    return profile.id


def seed_units(config: Config, key: str) -> list[Any]:
    conn = connect(config.db_path)
    try:
        return list(factories.seed_fake(conn, key)[2])
    finally:
        conn.close()


def wait_jobs(
    config: Config, ids: list[str], states: tuple[str, ...] = ("done",), timeout: float = 20
) -> None:
    conn = connect(config.db_path)
    try:
        end = time.monotonic() + timeout
        while True:
            jobs = [jobs_repo.get(conn, i) for i in ids]
            if all(j is not None and j.state in states for j in jobs):
                return
            if time.monotonic() > end:
                raise AssertionError([(j.id, j.state, j.error_code) for j in jobs if j])
            time.sleep(0.03)
    finally:
        conn.close()


def until_ready(c: TestClient, url: str) -> Any:
    end = time.monotonic() + 15
    while True:
        r = c.get(url)
        if r.status_code != 202 or time.monotonic() > end:
            assert r.status_code == 200, (url, r.status_code, r.text)
            return r
        time.sleep(0.03)


def download(c: TestClient, unit_ids: list[str]) -> list[str]:
    r = c.post("/api/files/downloads", json={"unit_ids": unit_ids})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["skipped"] == [], body
    return [j["id"] for j in body["created"]]


# ---- exit 1: download, lose the source, read ---------------------------------------------------------------
def test_downloaded_units_open_with_the_source_gone(tmp_path: Path) -> None:
    config = home(tmp_path)
    registry = TripwireRegistry([FakeAdapter()])
    with run(config, registry) as c:
        sign_in(c, config, "Member")
        manga = seed_units(config, "fake-manga")[0]  # fm-1
        batched = seed_units(config, "fake-long")[1]  # a 3asq-style batched chapter
        book = seed_units(config, "fake-book")[0]
        ids = download(c, [manga.id, batched.id, book.id])
        wait_jobs(config, ids)
        registry.armed = True  # every adapter call from here on raises
        for u in (manga, batched):
            ctx = c.get(f"/api/reader/units/{u.id}").json()
            assert ctx["kind"] == "pages" and ctx["local"] is True and ctx["unit"]["local"] == "ready"
            pages = until_ready(c, f"/api/reader/units/{u.id}/pages").json()
            assert pages["count"] >= 1
            img = c.get(pages["pages"][0]["url"])
            assert img.status_code == 200 and img.content[:4] == b"\x89PNG"
        assert c.get(f"/api/reader/units/{book.id}").json()["kind"] == "epub"
        man = until_ready(c, f"/api/reader/units/{book.id}/book").json()
        assert man["title"] and until_ready(c, f"/api/reader/units/{book.id}/book/spine/0").content
        c.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]


# ---- exit 2: kill mid-download, restart ---------------------------------------------------------------------
def test_kill_mid_download_then_restart_resumes_without_a_half_file(tmp_path: Path) -> None:
    config = home(tmp_path)
    slow = FakeAdapter(latency_s=0.15)
    with run(config, SimpleRegistry([slow])) as c:
        sign_in(c, config, "Member")
        unit = seed_units(config, "fake-manga")[0]
        (job_id,) = download(c, [unit.id])
        end = time.monotonic() + 10
        while sum(1 for call in slow.calls if call[0] == "fetch_page") < 2:  # it is really downloading
            assert time.monotonic() < end
            time.sleep(0.02)
    # the process is gone: nothing half-written is visible
    conn = connect(config.db_path)
    try:
        assert conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 0
        assert jobs_repo.get(conn, job_id).state in ("queued", "running", "waiting")  # type: ignore[union-attr]
    finally:
        conn.close()
    assert not list((config.content_dir / "library").rglob("*.cbz"))
    with run(config, SimpleRegistry([FakeAdapter()])) as c2:
        wait_jobs(config, [job_id])
        conn = connect(config.db_path)
        try:
            assert conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 1
        finally:
            conn.close()
        assert c2.app.state.local_index.get(unit.id) is not None  # type: ignore[attr-defined]
    assert len(list((config.content_dir / "library").rglob("*.cbz"))) == 1


# ---- exit 3: the content disk goes away and comes back -----------------------------------------------------
def test_missing_content_marker_means_unavailable_never_deleted(tmp_path: Path) -> None:
    config = home(tmp_path)
    with run(config, SimpleRegistry([FakeAdapter()])) as c:
        sign_in(c, config, "Member")
        unit = seed_units(config, "fake-manga")[0]
        wait_jobs(config, download(c, [unit.id]))
        marker = config.content_dir / defaults.ROOT_MARKER_NAME
        saved = marker.read_text()
        marker.unlink()
        c.app.state.storage_roots.recheck()  # type: ignore[attr-defined]
        assert c.get(f"/api/reader/units/{unit.id}").json()["unit"]["local"] == "unavailable"
        conn = connect(config.db_path)
        try:
            assert conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 1  # rows intact
        finally:
            conn.close()
        assert list((config.content_dir / "library").rglob("*.cbz"))  # nothing deleted
        marker.write_text(saved)
        c.app.state.storage_roots.recheck()  # type: ignore[attr-defined]
        assert c.get(f"/api/reader/units/{unit.id}").json()["unit"]["local"] == "ready"


# ---- exit 6 + INV-10: import CBZ / EPUB / PDF, read, delete ------------------------------------------------
def test_import_three_formats_read_them_and_delete_keeps_shelf_and_progress(tmp_path: Path) -> None:
    config = home(tmp_path, fake_sources=True)
    with run(config) as c:
        owner_id = sign_in(c, config, "Owner", owner=True)
        files = {
            "mine.cbz": build.cbz(3, info=ComicInfo(series="Imported CBZ", number="1", language_iso="en")),
            "book.epub": epub_build.epub({"c1.xhtml": "<h1>Imported</h1><p>text</p>"}, title="Imported EPUB"),
            "paper.pdf": b"%PDF-1.4\n" + b"0" * 64,
        }
        job_ids = []
        for name, data in files.items():
            r = c.put("/api/files/imports", params={"name": name}, content=data)
            assert r.status_code == 202, (name, r.text)
            job_ids.append(r.json()["id"])
        wait_jobs(config, job_ids)
        conn = connect(config.db_path)
        try:
            units = {
                r["title"]: r["unit_id"]
                for r in conn.execute(
                    "SELECT w.title AS title, u.id AS unit_id FROM units u JOIN tracks t ON t.id = u.track_id"
                    " JOIN works w ON w.id = t.work_id WHERE t.source_id = 'local'"
                )
            }
            assert len(units) == 3, units
            cbz_unit = units["Imported CBZ"]
            epub_unit = units["Imported EPUB"]
            pdf_unit = next(u for t, u in units.items() if "Imported" not in t)
            work_id = conn.execute(
                "SELECT t.work_id FROM units u JOIN tracks t ON t.id = u.track_id WHERE u.id = ?", (cbz_unit,)
            ).fetchone()[0]
            now = clock.now_iso()
            conn.execute(
                "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
                (owner_id, work_id, now, now),
            )
            conn.execute(
                "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at)"
                " VALUES (?,?,?,?,1,?)",
                (owner_id, cbz_unit, work_id, "partial", now),
            )
        finally:
            conn.close()
        assert c.get(f"/api/reader/units/{cbz_unit}").json()["kind"] == "pages"
        pages = until_ready(c, f"/api/reader/units/{cbz_unit}/pages").json()
        assert pages["count"] == 3 and c.get(pages["pages"][0]["url"]).status_code == 200
        assert c.get(f"/api/reader/units/{epub_unit}").json()["kind"] == "epub"
        assert until_ready(c, f"/api/reader/units/{epub_unit}/book/spine/0").status_code == 200
        assert c.get(f"/api/reader/units/{pdf_unit}").json()["page_source"] == "pdf"
        assert until_ready(c, f"/api/reader/units/{pdf_unit}/pages").json()["count"] > 0
        for unit_id in (cbz_unit, epub_unit, pdf_unit):
            assert c.delete(f"/api/files/units/{unit_id}").status_code == 204
        conn = connect(config.db_path)
        try:
            assert conn.execute("SELECT count(*) FROM local_files").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM shelf_entries").fetchone()[0] == 1  # INV-10
            assert conn.execute("SELECT count(*) FROM reading_state").fetchone()[0] == 1
            assert conn.execute("SELECT count(*) FROM units WHERE id = ?", (cbz_unit,)).fetchone()[0] == 1
            assert conn.execute("SELECT count(*) FROM units WHERE id = ?", (epub_unit,)).fetchone()[0] == 0
        finally:
            conn.close()


# ---- exit 4: backup and restore -----------------------------------------------------------------------------
def test_backup_through_the_api_restores_both_profiles_into_a_scratch_instance(tmp_path: Path) -> None:
    config = home(tmp_path)
    with run(config, SimpleRegistry([FakeAdapter()])) as c:
        owner_id = sign_in(c, config, "Owner", owner=True)
        conn = connect(config.db_path)
        try:
            member = factories.make_profile(conn, name="Member")
            work = factories.make_work(conn, title="Restorable")
            track = factories.make_track(conn, work.id)
            units = factories.make_units(conn, track.id, 2)
            now = clock.now_iso()
            for pid, unit in ((owner_id, units[0]), (member.id, units[1])):
                conn.execute(
                    "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
                    (pid, work.id, now, now),
                )
                conn.execute(
                    "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at)"
                    " VALUES (?,?,?,?,1,?)",
                    (pid, unit.id, work.id, "read", now),
                )
        finally:
            conn.close()
        assert c.post("/api/backups").status_code == 202
        end = time.monotonic() + 15
        while True:
            body = c.get("/api/backups").json()
            if body["items"] and not body["running"]:
                break
            assert time.monotonic() < end, body
            time.sleep(0.05)
        item = body["items"][0]
        assert item["verified"] is True and (config.backup_dir / item["name"]).is_file()
    scratch = tmp_path / "scratch"
    assert cli.verify_backup(config.backup_dir / item["name"]) is True
    cli.restore_backup(config, config.backup_dir / item["name"], scratch)
    restored = Config(data_dir=scratch, ram_cache_bytes=64 * 2**20)
    conn = connect(restored.db_path)
    try:
        assert conn.execute("SELECT count(*) FROM shelf_entries").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM reading_state").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM profiles").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
    finally:
        conn.close()
