"""The download engine (STUB: P3-2; plan 6 P3-2).

Contract for the app wiring: ``DownloadEngine(db_path, registry, caches, fetcher, store, local_index)``;
``start()`` / ``stop()``; ``pause()`` / ``resume()``; ``progress()`` -> in-memory progress by job id merged into
E46; ``on_progress(profile_id, unit_id)`` is the auto-download hook (enqueue only, never block).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from oneshelf.core.caches import Caches
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import ContentStore
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.sources.base import SourceRegistry


@dataclass(frozen=True)
class JobProgress:
    pages_done: int | None = None
    pages_total: int | None = None
    received_bytes: int | None = None
    total_bytes: int | None = None


class DownloadEngine:
    def __init__(
        self,
        db_path: Path,
        registry: SourceRegistry,
        caches: Caches,
        fetcher: ReaderFetcher,
        store: ContentStore,
        local_index: LocalIndex,
    ) -> None:
        raise NotImplementedError("P3-2")

    def start(self) -> None:
        raise NotImplementedError("P3-2")

    def stop(self) -> None:
        raise NotImplementedError("P3-2")

    def pause(self) -> None:
        raise NotImplementedError("P3-2")

    def resume(self) -> None:
        raise NotImplementedError("P3-2")

    def progress(self) -> Mapping[str, JobProgress]:
        raise NotImplementedError("P3-2")

    def on_progress(self, profile_id: str, unit_id: str) -> None:
        raise NotImplementedError("P3-2")
