"""DownloadReleaseSink: "download new releases" through phase 3's eligibility check and job queue (P4-12, INV-9)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from oneshelf.files.household_repo import FilesSettings, put_files_settings
from oneshelf.files.local_index import LocalIndex
from oneshelf.follows.download_sink import DownloadReleaseSink
from oneshelf.follows.types import ProfileRelease
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories


class _Engine:
    def __init__(self, fail: bool = False) -> None:
        self.wakes = 0
        self.fail = fail

    def wake(self) -> None:
        self.wakes += 1
        if self.fail:
            raise RuntimeError("engine is gone")


def _db_path(db: sqlite3.Connection) -> Path:
    return Path(db.execute("PRAGMA database_list").fetchone()["file"])


def _sink(db: sqlite3.Connection, engine: Any) -> DownloadReleaseSink:
    registry = SimpleRegistry([FakeAdapter()])
    registry.sync_from_db(db)
    return DownloadReleaseSink(_db_path(db), registry, LocalIndex(), engine, None)


def _jobs(db: sqlite3.Connection) -> list[tuple[str, str]]:
    return [
        (r["unit_id"], r["requested_by"])
        for r in db.execute(
            "SELECT unit_id, requested_by FROM file_jobs WHERE kind='download' ORDER BY rowid"
        )
    ]


def _release(profile_id: str, track: Any, unit_ids: list[str]) -> ProfileRelease:
    return ProfileRelease(profile_id, track.id, track.work_id, tuple(unit_ids), True)


def test_download_allowed_follows_the_household_source_policy(db: sqlite3.Connection) -> None:
    sink = _sink(db, _Engine())
    assert sink.download_allowed("fake") is True  # SOURCE_DOWNLOADS_DEFAULT
    assert sink.download_allowed("noorbook") is False  # O-16: off unless the owner switches it on
    assert sink.download_allowed("webtoon") is False  # DOWNLOADS_NEVER
    assert sink.download_allowed("no-such-source") is False
    put_files_settings(db, FilesSettings(source_downloads={"fake": False}))
    assert sink.download_allowed("fake") is False


def test_eligible_units_are_queued_for_the_profile_and_the_engine_woken_once(db: sqlite3.Connection) -> None:
    _, track, units = factories.seed_fake(db, "fake-manga")
    p = factories.make_profile(db, name="Reader")
    engine = _Engine()
    _sink(db, engine).on_releases(db, [_release(p.id, track, [units[0].id, units[1].id])])
    assert _jobs(db) == [(units[0].id, p.id), (units[1].id, p.id)]
    assert engine.wakes == 1


def test_ineligible_and_already_queued_units_are_skipped(db: sqlite3.Connection) -> None:
    _, track, units = factories.seed_fake(db, "fake-manga")
    p, q = factories.make_profile(db, name="P"), factories.make_profile(db, name="Q")
    engine = _Engine()
    sink = _sink(db, engine)
    # units[3] (fm-3) is an external chapter: not downloadable; units[0] is asked for by two profiles
    sink.on_releases(
        db, [_release(p.id, track, [units[0].id, units[3].id]), _release(q.id, track, [units[0].id])]
    )
    assert _jobs(db) == [(units[0].id, p.id)]
    assert engine.wakes == 1


def test_nothing_queued_when_the_owner_turned_the_source_off(db: sqlite3.Connection) -> None:
    _, track, units = factories.seed_fake(db, "fake-manga")
    p = factories.make_profile(db, name="P")
    put_files_settings(db, FilesSettings(source_downloads={"fake": False}))
    engine = _Engine()
    _sink(db, engine).on_releases(db, [_release(p.id, track, [units[0].id])])
    assert _jobs(db) == []
    assert engine.wakes == 0


def test_on_releases_never_raises(db: sqlite3.Connection) -> None:
    _, track, units = factories.seed_fake(db, "fake-manga")
    p = factories.make_profile(db, name="P")
    engine = _Engine(fail=True)
    sink = _sink(db, engine)
    sink.on_releases(db, [_release(p.id, track, [units[0].id])])  # wake raises: logged, not raised
    assert engine.wakes == 1
    closed = sqlite3.connect(":memory:")
    closed.close()
    sink.on_releases(
        closed, [_release(p.id, track, [units[1].id])]
    )  # a broken connection: logged, not raised
