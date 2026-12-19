"""P3-5: the nightly online backup (plan 6 P3-5, S-13)."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from oneshelf.api.schemas import ProgressWrite
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.files import backup as bk
from oneshelf.files import household_repo as hr
from oneshelf.files.types import StorageUnavailable
from oneshelf.progress import service as progress_service
from tests import factories
from tests.unit.files.fake_roots import FakeRoots


@pytest.fixture
def cfg(db: sqlite3.Connection, tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "db", backup_dir_override=tmp_path / "bk")


@pytest.fixture
def roots(tmp_path: Path) -> FakeRoots:
    return FakeRoots(tmp_path / "bk")


def _populate(db: sqlite3.Connection) -> dict[str, Any]:
    owner = factories.make_profile(db, name="Owner", is_owner=True)
    member = factories.make_profile(db, name="Member")
    factories.make_session(db, owner.id, pin_verified_at=clock.now_iso())
    factories.make_session(db, member.id)
    work = factories.make_work(db, title="W")
    track = factories.make_track(db, work.id)
    units = factories.make_units(db, track.id, 2)
    for p in (owner, member):
        db.execute(
            "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
            (p.id, work.id, clock.now_iso(), clock.now_iso()),
        )
    return {"owner": owner, "member": member, "work": work, "units": units}


def test_backup_copy_opens_has_no_sessions_and_keeps_the_data(
    db: sqlite3.Connection, cfg: Config, roots: FakeRoots
) -> None:
    seeded = _populate(db)
    item = bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    path = roots.backup_dir / item.name
    assert path.exists() and item.verified and item.size_bytes == path.stat().st_size
    assert item.name.startswith("oneshelf-") and item.name.endswith(".db")
    assert not list(roots.backup_dir.glob("*.part"))
    assert not list(roots.backup_dir.glob("*-wal")) and not list(roots.backup_dir.glob("*-shm"))
    copy = sqlite3.connect(path)
    try:
        assert copy.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
        assert copy.execute("SELECT count(*) FROM profiles").fetchone()[0] == 2
        assert copy.execute("SELECT count(*) FROM shelf_entries").fetchone()[0] == 2
        hashes = copy.execute("SELECT pin_hash FROM profiles WHERE is_owner = 1").fetchone()[0]
        assert hashes.startswith("scrypt$")
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        copy.close()
    assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 2  # the live database is untouched
    assert item.schema_version >= 4
    assert seeded["work"].id


def test_backup_root_unavailable_fails_and_writes_nothing(
    db: sqlite3.Connection, cfg: Config, roots: FakeRoots, tmp_path: Path
) -> None:
    roots.state = "unavailable"
    with pytest.raises(StorageUnavailable):
        bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    assert not roots.backup_dir.exists() or not any(roots.backup_dir.iterdir())
    assert not any(p.suffix in {".db", ".part"} for p in tmp_path.rglob("oneshelf-*"))


def _at(day: int, hour: int = 4) -> datetime:
    return datetime(2026, 1, 1, hour, 30, tzinfo=UTC) + timedelta(days=day)


def test_retention_over_40_days_keeps_7_daily_and_4_weekly(
    db: sqlite3.Connection, cfg: Config, roots: FakeRoots, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = {"now": _at(0)}
    monkeypatch.setattr(clock, "now", lambda: current["now"])
    for d in range(40):
        current["now"] = _at(d)
        bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    items = bk.list_backups(roots.backup_dir)
    assert len(items) == 11
    names = [i.name for i in items]
    assert names[0] == "oneshelf-20260209-043000.db"  # newest first, day 39
    daily = [n for n in names if n >= "oneshelf-20260203"]
    assert len(daily) == 7
    weeks = {datetime.strptime(n[9:17], "%Y%m%d").isocalendar()[:2] for n in names if n not in daily}
    assert len(weeks) == 4
    assert bk.list_backups(roots.backup_dir)[0].verified
    for n in names:  # every kept backup keeps its sidecar and vice versa
        assert (roots.backup_dir / (n[:-3] + ".json")).exists()
    assert len(list(roots.backup_dir.glob("*.json"))) == 11


def test_retention_follows_the_settings(
    db: sqlite3.Connection, cfg: Config, roots: FakeRoots, monkeypatch: pytest.MonkeyPatch
) -> None:
    hr.put_files_settings(db, hr.FilesSettings(keep_daily=2, keep_weekly=0))
    current = {"now": _at(0)}
    monkeypatch.setattr(clock, "now", lambda: current["now"])
    for d in range(10):
        current["now"] = _at(d)
        bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    assert len(bk.list_backups(roots.backup_dir)) == 2


def test_a_stray_db_without_a_sidecar_is_never_deleted(
    db: sqlite3.Connection, cfg: Config, roots: FakeRoots, monkeypatch: pytest.MonkeyPatch
) -> None:
    roots.backup_dir.mkdir(parents=True)
    stray = roots.backup_dir / "oneshelf-20200101-000000.db"
    stray.write_bytes(b"not ours")
    other = roots.backup_dir / "notes.db"
    other.write_bytes(b"x")
    current = {"now": _at(0)}
    monkeypatch.setattr(clock, "now", lambda: current["now"])
    for d in range(12):
        current["now"] = _at(d)
        bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    assert stray.exists() and other.exists()
    assert stray.name not in [i.name for i in bk.list_backups(roots.backup_dir)]


def test_the_last_verified_backup_is_never_pruned(tmp_path: Path) -> None:
    keep = bk.choose_keep(
        [("oneshelf-20260101-043000.db", _at(0))],
        keep_daily=1,
        keep_weekly=0,
        newest_verified="oneshelf-20250101-043000.db",
    )
    assert "oneshelf-20250101-043000.db" in keep


def test_a_failed_run_leaves_no_part_file_and_keeps_old_backups(
    db: sqlite3.Connection, cfg: Config, roots: FakeRoots, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    monkeypatch.setattr(bk, "_integrity_ok", lambda conn: False)
    time.sleep(1.05)
    with pytest.raises(bk.BackupFailed):
        bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    assert [p.name for p in roots.backup_dir.glob("*.part")] == []
    assert [i.name for i in bk.list_backups(roots.backup_dir)] == [first.name]


def test_s13_a_progress_write_during_a_backup_is_not_stalled(
    tmp_path: Path, db: sqlite3.Connection, cfg: Config, roots: FakeRoots
) -> None:
    seeded = _populate(db)
    db.execute("CREATE TABLE filler(x BLOB)")
    blob = b"\0" * (1 << 20)
    db.execute("BEGIN")
    for _ in range(64):
        db.execute("INSERT INTO filler VALUES (?)", (blob,))
    db.execute("COMMIT")
    writer = connect(cfg.db_path)
    unit_id = seeded["units"][0].id
    done = threading.Event()
    errors: list[BaseException] = []

    def backup() -> None:
        try:
            bk.run_backup(cfg, roots)  # type: ignore[arg-type]
        except BaseException as e:  # pragma: no cover
            errors.append(e)
        finally:
            done.set()

    t = threading.Thread(target=backup)
    t.start()
    latencies: list[float] = []
    revision = 0
    while not done.is_set():
        started = time.perf_counter()
        written = progress_service.write(
            writer,
            seeded["owner"].id,
            unit_id,
            ProgressWrite.model_validate(
                {
                    "base_revision": revision,
                    "state": "partial",
                    "fraction": 0.3,
                    "locator": {"type": "pages", "page_index": 1, "page_count": 6},
                    "client_id": "t",
                }
            ),
        )
        latencies.append((time.perf_counter() - started) * 1000)
        revision = written.revision
        time.sleep(0.01)
    t.join()
    writer.close()
    assert not errors
    assert len(latencies) >= 20
    latencies.sort()
    p95 = latencies[int(len(latencies) * 0.95) - 1]
    print(f"S-13: {len(latencies)} writes during backup, p95={p95:.1f} ms, max={latencies[-1]:.1f} ms")
    assert p95 <= 250


def test_a_clock_that_jumps_back_never_prunes_the_backup_just_made(
    db: sqlite3.Connection, cfg: Config, roots: FakeRoots, monkeypatch: pytest.MonkeyPatch
) -> None:
    hr.put_files_settings(db, hr.FilesSettings(keep_daily=1, keep_weekly=0))
    current = {"now": _at(10)}
    monkeypatch.setattr(clock, "now", lambda: current["now"])
    bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    current["now"] = _at(1)  # the wall clock jumps back
    item = bk.run_backup(cfg, roots)  # type: ignore[arg-type]
    assert item.name in [i.name for i in bk.list_backups(roots.backup_dir)]
