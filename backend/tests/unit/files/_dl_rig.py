"""Shared rig for the download-engine unit tests: a migrated database, a FakeAdapter registry, caches, a
ReaderFetcher, a FakeContentStore and a DownloadEngine driven synchronously through ``engine.step()``."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.core.caches import build_caches
from oneshelf.core.ids import new_id
from oneshelf.files import jobs_repo
from oneshelf.files.downloads import DownloadEngine
from oneshelf.files.household_repo import FilesSettings, put_files_settings
from oneshelf.files.local_index import LocalIndex
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.reader.pdf_types import FakePdfRenderer
from oneshelf.sources.base import SourceAdapter
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.content_store import FakeContentStore


class Rig:
    def __init__(self, tmp: Path, db: sqlite3.Connection, adapter: SourceAdapter | None = None) -> None:
        self.db = db
        self.db_path = Path(db.execute("PRAGMA database_list").fetchone()["file"])
        self.adapter = adapter or FakeAdapter()
        self.registry = SimpleRegistry([self.adapter])
        self.registry.sync_from_db(db)
        self.caches = build_caches(Config(data_dir=tmp / "data", ram_cache_bytes=64 * 2**20))
        self.index = LocalIndex()
        self.store = FakeContentStore(tmp / "content", self.index, min_free_bytes=0)
        self.fetcher = ReaderFetcher(self.registry, self.caches, workers=2, pdf_renderer=FakePdfRenderer())
        self.engine = self.new_engine()
        self.profile = factories.make_profile(db, name=f"Requester {new_id()[:6]}")

    def new_engine(self) -> DownloadEngine:
        return DownloadEngine(
            self.db_path,
            self.registry,
            self.caches,
            self.fetcher,
            self.store,
            self.index,
            poll_s=0.02,
            rng=lambda: 1.0,
        )

    def job_for(self, unit_id: str, profile_id: str | None = None) -> jobs_repo.JobRow:
        job = jobs_repo.insert_download(self.db, unit_id, profile_id or self.profile.id)
        assert job is not None
        return job

    def job(self, job_id: str) -> jobs_repo.JobRow:
        row = jobs_repo.get(self.db, job_id)
        assert row is not None
        return row

    def run_all(self, limit: int = 50) -> int:
        n = 0
        while n < limit and self.engine.step():
            n += 1
        return n

    def advance(self, seconds: float, monkeypatch: pytest.MonkeyPatch) -> None:
        later = clock.now() + timedelta(seconds=seconds)
        monkeypatch.setattr(clock, "now", lambda: later)

    def settings(self, **kw: Any) -> None:
        put_files_settings(self.db, FilesSettings(**kw))

    def step_idle(self) -> bool:
        return not self.engine.step()

    def fetch_pages_calls(self) -> int:
        assert isinstance(self.adapter, FakeAdapter)
        return sum(1 for c in self.adapter.calls if c[0] == "fetch_page")


def make_rig(tmp_path: Path, db: sqlite3.Connection) -> Iterator[Rig]:
    """The body of each test module's own ``rig`` fixture."""
    r = Rig(tmp_path, db)
    yield r
    r.engine.stop()
    r.fetcher.close()
