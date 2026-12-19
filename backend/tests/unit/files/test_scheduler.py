"""P3-5: the backup scheduler thread (plan 6 P3-5): one run per slot, catch-up after a miss, never two at once."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from oneshelf.api.schemas import BackupItem
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.files import household_repo as hr
from oneshelf.files.scheduler import BackupScheduler
from oneshelf.files.types import StorageUnavailable
from oneshelf.settings import defaults
from tests.unit.files.fake_roots import FakeRoots


class Harness:
    def __init__(self, cfg: Config, roots: FakeRoots, start: datetime) -> None:
        self.now = start
        self.runs: list[datetime] = []
        self.gate: threading.Event | None = None
        self.fail: BaseException | None = None
        self.sched = BackupScheduler(cfg, roots, run=self._run, local_now=lambda: self.now)  # type: ignore[arg-type]

    def _run(self, config: Config, roots: object, **_: object) -> BackupItem:
        self.runs.append(self.now)
        if self.gate is not None:
            assert self.gate.wait(5)
        if self.fail is not None:
            raise self.fail
        return BackupItem(
            name="n", created_at=clock.to_iso(self.now), size_bytes=1, schema_version=4, verified=True
        )

    def advance(self, **kw: float) -> None:
        self.now += timedelta(**kw)

    def tick(self) -> None:
        self.sched.tick()
        self.sched.join(5)


def _t(h: int, m: int, day: int = 10) -> datetime:
    return datetime(2026, 3, day, h, m, tzinfo=UTC)


@pytest.fixture
def cfg(db: sqlite3.Connection, tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "db", backup_dir_override=tmp_path / "bk")


@pytest.fixture
def roots(tmp_path: Path) -> FakeRoots:
    return FakeRoots(tmp_path / "bk")


def _seed_backup(roots: FakeRoots, when: datetime) -> None:
    roots.backup_dir.mkdir(parents=True, exist_ok=True)
    name = f"oneshelf-{when:%Y%m%d-%H%M%S}.db"
    (roots.backup_dir / name).write_bytes(b"x")
    (roots.backup_dir / (name[:-3] + ".json")).write_text(
        f'{{"created_at": "{clock.to_iso(when)}", "size_bytes": 1, "schema_version": 4}}'
    )


def test_runs_once_at_the_set_minute_and_not_again(cfg: Config, roots: FakeRoots) -> None:
    _seed_backup(roots, _t(4, 30, 9))  # yesterday's run happened
    h = Harness(cfg, roots, _t(4, 29))
    h.sched.start_state()
    h.tick()
    assert h.runs == []
    h.advance(minutes=1)
    h.tick()
    assert len(h.runs) == 1
    for _ in range(5):
        h.advance(minutes=1)
        h.tick()
    assert len(h.runs) == 1
    h.advance(days=1)
    h.now = _t(4, 30, 11)
    h.tick()
    assert len(h.runs) == 2


def test_a_missed_run_starts_after_the_catch_up_delay(cfg: Config, roots: FakeRoots) -> None:
    _seed_backup(roots, _t(4, 30, 8))  # the 04:30 of the 9th and 10th were missed; it is 10th 09:00
    h = Harness(cfg, roots, _t(9, 0))
    h.sched.start_state()
    h.tick()
    assert h.runs == []
    h.advance(seconds=defaults.BACKUP_CATCH_UP_DELAY_S - 1)
    h.tick()
    assert h.runs == []
    h.advance(seconds=2)
    h.tick()
    assert len(h.runs) == 1
    h.advance(minutes=5)
    h.tick()
    assert len(h.runs) == 1


def test_no_catch_up_when_the_last_slot_was_served(cfg: Config, roots: FakeRoots) -> None:
    _seed_backup(roots, _t(4, 30))
    h = Harness(cfg, roots, _t(9, 0))
    h.sched.start_state()
    h.advance(hours=1)
    h.tick()
    assert h.runs == []


def test_a_disabled_backup_never_runs_and_has_no_next_run(
    cfg: Config, roots: FakeRoots, db: sqlite3.Connection
) -> None:
    hr.put_files_settings(db, hr.FilesSettings(backup_enabled=False))
    h = Harness(cfg, roots, _t(4, 29))
    h.sched.start_state()
    h.advance(hours=30)
    h.tick()
    assert h.runs == [] and h.sched.state().next_run_at is None


def test_a_settings_change_applies_without_a_restart(
    cfg: Config, roots: FakeRoots, db: sqlite3.Connection
) -> None:
    _seed_backup(roots, _t(4, 30, 9))
    h = Harness(cfg, roots, _t(10, 0))
    h.sched.start_state()
    h.tick()
    assert h.runs == []
    hr.put_files_settings(db, hr.FilesSettings(backup_time="10:05"))
    h.advance(minutes=6)
    h.tick()
    assert len(h.runs) == 1


def test_never_two_runs_at_once(cfg: Config, roots: FakeRoots) -> None:
    h = Harness(cfg, roots, _t(4, 30))
    h.gate = threading.Event()
    assert h.sched.run_now() is True
    assert h.sched.state().running is True
    assert h.sched.run_now() is False
    h.sched.tick()  # a slot arrives while a run is going: no second run
    h.gate.set()
    h.sched.join(5)
    assert len(h.runs) == 1 and h.sched.state().running is False


def test_a_failure_is_kept_for_e56_and_a_success_clears_it(cfg: Config, roots: FakeRoots) -> None:
    h = Harness(cfg, roots, _t(4, 30))
    h.fail = StorageUnavailable("gone")
    assert h.sched.run_now()
    h.sched.join(5)
    assert h.sched.state().last_error_code == "STORAGE_UNAVAILABLE"
    h.fail = RuntimeError("boom")
    h.sched.run_now()
    h.sched.join(5)
    assert h.sched.state().last_error_code == "INTERNAL"
    h.fail = None
    h.sched.run_now()
    h.sched.join(5)
    assert h.sched.state().last_error_code is None


def test_next_run_at_is_the_next_slot(cfg: Config, roots: FakeRoots) -> None:
    h = Harness(cfg, roots, _t(9, 0))
    s = h.sched.state()
    assert s.next_run_at == clock.to_iso(_t(4, 30, 11))
    assert s.location_state == "ok"


def test_start_and_stop_run_a_real_thread(cfg: Config, roots: FakeRoots) -> None:
    sched = BackupScheduler(cfg, roots)  # type: ignore[arg-type]
    sched.start()
    sched.stop()
    assert not sched.is_alive()


def test_slot_follows_the_zone_across_a_dst_change() -> None:
    from zoneinfo import ZoneInfo

    from oneshelf.files.scheduler import _next_slot, _previous_slot

    berlin = ZoneInfo("Europe/Berlin")  # clocks go forward on 2026-03-29 at 02:00
    before = datetime(2026, 3, 28, 12, 0, tzinfo=berlin)  # +01:00
    slot = _next_slot(before, "04:00")
    assert slot.utcoffset() == timedelta(hours=2)  # 04:00 local that day is +02:00, not the stale +01:00
    assert slot.astimezone(UTC) == datetime(2026, 3, 29, 2, 0, tzinfo=UTC)
    after = datetime(2026, 3, 29, 12, 0, tzinfo=berlin)
    assert _previous_slot(after, "04:00").astimezone(UTC) == datetime(2026, 3, 29, 2, 0, tzinfo=UTC)
    assert _previous_slot(after, "01:30").astimezone(UTC) == datetime(2026, 3, 29, 0, 30, tzinfo=UTC)


def test_default_clock_uses_the_server_zone_not_a_fixed_offset(monkeypatch: pytest.MonkeyPatch) -> None:
    from zoneinfo import ZoneInfo

    from oneshelf.files.scheduler import _local_zone

    monkeypatch.setenv("TZ", "Europe/Berlin")
    assert _local_zone() == ZoneInfo(
        "Europe/Berlin"
    )  # a zone, so a slot on a DST-change day gets that day's offset
    monkeypatch.setenv("TZ", "Not/AZone")
    assert _local_zone() is None
