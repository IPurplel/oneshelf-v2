"""Limits inside the download engine: a job that was queued before the account ran out does not get through."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.core import clock
from oneshelf.files import limits, limits_repo
from oneshelf.follows.download_sink import DownloadReleaseSink
from oneshelf.follows.types import ProfileRelease
from oneshelf.settings import defaults
from tests import factories
from tests.unit.files._dl_rig import Rig, make_rig


@pytest.fixture
def rig(tmp_path: Path, db: sqlite3.Connection) -> Iterator[Rig]:
    yield from make_rig(tmp_path, db)


def _units(rig: Rig) -> list[str]:
    return [u.id for u in factories.seed_fake(rig.db, "fake-long")[2]]


def _limit(rig: Rig, **kw: object) -> None:
    limits_repo.put(rig.db, rig.profile.id, limits_repo.AccountLimits(**kw))  # type: ignore[arg-type]


def test_a_queued_job_fails_once_the_account_is_blocked(rig: Rig) -> None:
    job = rig.job_for(_units(rig)[0])
    _limit(rig, downloads_blocked=True)
    rig.engine.step()
    got = rig.job(job.id)
    assert (got.state, got.error_code) == ("failed", "DOWNLOADS_BLOCKED")
    assert rig.fetch_pages_calls() == 0


def test_a_file_larger_than_what_is_left_is_not_saved(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(defaults, "GiB", 1)  # a limit of 10 "GiB" is 10 bytes here
    _limit(rig, storage_gib=10)
    job = rig.job_for(_units(rig)[0])
    rig.engine.step()
    got = rig.job(job.id)
    assert (got.state, got.error_code) == ("failed", "STORAGE_LIMIT")
    assert rig.store.commits == [] and not list(rig.store.root.glob(f"**/{job.id}/*"))


def test_auto_download_and_followed_releases_stop_at_the_limit(rig: Rig) -> None:
    units = _units(rig)
    rig.db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at)"
        " VALUES (?, 'auto_download', '{\"next_units\": 3}', ?)",
        (rig.profile.id, clock.now_iso()),
    )
    rig.engine.on_progress(rig.profile.id, units[0])
    rig.engine.drain_auto()
    assert len(limits_repo.active_job_ids(rig.db, rig.profile.id)) == 3
    _limit(rig, storage_gib=0)
    rig.engine.on_progress(rig.profile.id, units[6])
    rig.engine.drain_auto()
    assert len(limits_repo.active_job_ids(rig.db, rig.profile.id)) == 3
    track = rig.db.execute("SELECT track_id FROM units WHERE id = ?", (units[0],)).fetchone()[0]
    work = rig.db.execute("SELECT work_id FROM tracks WHERE id = ?", (track,)).fetchone()[0]
    sink = DownloadReleaseSink(rig.db_path, rig.registry, rig.index, rig.engine, rig.caches)
    fields = {
        "profile_id": rig.profile.id,
        "work_id": work,
        "track_id": track,
        "unit_ids": tuple(units[4:6]),
        "download_new": True,
    }
    names = ProfileRelease.__dataclass_fields__
    sink.on_releases(rig.db, [ProfileRelease(**{k: fields.get(k, "") for k in names})])
    assert sink.queued == 0 and sink.skipped == 2


def test_the_owner_has_no_limit(db: sqlite3.Connection) -> None:
    owner, _ = factories.make_owner(db)
    assert limits.allowance(db, owner.id) == limits.Allowance(None, None)
