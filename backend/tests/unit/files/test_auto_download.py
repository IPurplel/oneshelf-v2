"""Auto-download while reading (O-20, INV-8): off by default, next N eligible units, never for excluded sources."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.core import clock
from oneshelf.files import auto_download, jobs_repo
from tests import factories
from tests.unit.files._dl_rig import Rig, make_rig


@pytest.fixture
def rig(tmp_path: Path, db: sqlite3.Connection) -> Iterator[Rig]:
    yield from make_rig(tmp_path, db)


def _set_next(rig: Rig, n: int) -> None:
    rig.db.execute(
        "INSERT OR REPLACE INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (rig.profile.id, "auto_download", json.dumps({"next_units": n}), clock.now_iso()),
    )


def _queued(rig: Rig) -> list[str]:
    return [r["unit_id"] for r in rig.db.execute("SELECT unit_id FROM file_jobs ORDER BY created_at, rowid")]


def test_off_by_default(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-long")
    rig.engine.on_progress(rig.profile.id, units[0].id)
    rig.engine.drain_auto()
    assert _queued(rig) == []


def test_n_equals_two_queues_exactly_the_next_two_eligible_units(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-long")
    _set_next(rig, 2)
    rig.engine.on_progress(rig.profile.id, units[0].id)
    rig.engine.drain_auto()
    assert _queued(rig) == [units[1].id, units[2].id]
    row = jobs_repo.list_for(rig.db, rig.profile.id, "active")
    assert len(row) == 2 and all(j.requested_by == rig.profile.id for j in row)


def test_an_ineligible_unit_is_skipped_not_counted(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")  # fm-1, fm-2a, fm-2b, fm-3 (external), fm-4
    _set_next(rig, 2)
    rig.engine.on_progress(rig.profile.id, units[0].id)
    rig.engine.drain_auto()
    assert _queued(rig) == [units[1].id, units[4].id]  # 2a (preferred duplicate), skip external 3, then 4


def test_once_per_profile_and_unit_per_process(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-long")
    _set_next(rig, 1)
    rig.engine.on_progress(rig.profile.id, units[0].id)
    rig.engine.drain_auto()
    first = jobs_repo.list_for(rig.db, None, "active")[0]
    jobs_repo.transition(rig.db, first.id, "cancelled")
    rig.engine.on_progress(rig.profile.id, units[0].id)
    rig.engine.drain_auto()
    assert _queued(rig) == [units[1].id]  # the memo: no second attempt for the same (profile, unit)


def test_units_already_local_or_queued_count_as_covered(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-long")
    _set_next(rig, 2)
    rig.job_for(units[1].id)  # already queued by someone
    rig.engine.on_progress(rig.profile.id, units[0].id)
    rig.engine.drain_auto()
    assert _queued(rig) == [units[1].id, units[2].id]


def test_never_for_a_policy_excluded_source(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-long")
    _set_next(rig, 3)
    rig.settings(source_downloads={"fake": False})
    rig.engine.on_progress(rig.profile.id, units[0].id)
    rig.engine.drain_auto()
    assert _queued(rig) == []


def test_the_put_returns_before_any_job_row_exists(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-long")
    _set_next(rig, 2)
    auto_download.set_hook(rig.engine.on_progress)
    try:
        auto_download.notify_progress(rig.profile.id, units[0].id)  # what progress.service.write calls
        assert _queued(rig) == []  # only a hand-off: the engine's own thread does the work
        rig.engine.drain_auto()
        assert len(_queued(rig)) == 2
    finally:
        auto_download.set_hook(None)


def test_the_worker_thread_picks_it_up(rig: Rig) -> None:
    import time

    _, _, units = factories.seed_fake(rig.db, "fake-long")
    _set_next(rig, 1)
    rig.engine.start()
    rig.engine.on_progress(rig.profile.id, units[0].id)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not _queued(rig):
        time.sleep(0.02)
    assert _queued(rig) == [units[1].id]
