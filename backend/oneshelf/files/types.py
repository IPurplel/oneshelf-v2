"""Shared types of the files package (CONTRACT FILE; plan 4.3). Dataclasses and protocols only: no I/O."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

RootKind = Literal["data", "cache", "content", "backup"]
RootState = Literal["ok", "unavailable", "unadopted"]
LocalFormat = Literal["cbz", "epub", "pdf"]
Origin = Literal["download", "import"]
JobKind = Literal["download", "import"]
JobState = Literal["queued", "running", "waiting", "done", "failed", "cancelled"]
WaitReason = Literal["backoff", "preempted", "storage", "space", "paused", "source_disabled"]


@dataclass(frozen=True)
class RootStatus:
    kind: RootKind
    path: Path
    state: RootState
    root_id: str | None
    free_bytes: int | None
    total_bytes: int | None


class LazyNames(Sequence[str]):
    """Page member names parsed from ``meta_json`` on first use. Building the ``LocalIndex`` for 20 000 files must
    stay under ``TARGET_LOCAL_INDEX_LOAD_MS`` (S-14); decoding every page list at startup would not. Behaves like the
    tuple of names it stands for (length, indexing, iteration, equality with any sequence of the same names)."""

    __slots__ = ("_names", "_src")

    def __init__(self, source_json: str) -> None:
        self._src = source_json
        self._names: tuple[str, ...] | None = None

    def _get(self) -> tuple[str, ...]:
        names = self._names
        if names is None:
            import json

            pages = json.loads(self._src).get("pages")
            names = self._names = tuple(pages) if isinstance(pages, list) else ()
        return names

    def __len__(self) -> int:
        return len(self._get())

    def __getitem__(self, index: Any) -> Any:
        return self._get()[index]

    def __iter__(self) -> Iterator[str]:
        return iter(self._get())

    def __eq__(self, other: object) -> bool:
        if isinstance(other, LazyNames):
            return self._get() == other._get()
        if isinstance(other, (tuple, list)):
            return self._get() == tuple(other)
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self._get())

    def __repr__(self) -> str:
        return f"LazyNames({self._get()!r})"


@dataclass(frozen=True)
class LocalFile:
    """One permanent file (a row of ``local_files``). ``rel_path`` is relative to the content root.

    ``page_names`` is a sequence of strings: a tuple when built in code, a ``LazyNames`` when loaded from the
    database (decode cost paid on first use). Always read it as a ``Sequence[str]``."""

    unit_id: str
    rel_path: str
    format: LocalFormat
    size_bytes: int
    sha256: str
    page_names: Sequence[str]  # cbz: member names in reading order; otherwise ()
    page_count: int | None
    origin: Origin
    created_at: str

    @property
    def version(self) -> str:
        """Identity of this file's content: part of every cache key and URL derived from it."""
        return self.sha256[:12]


@dataclass(frozen=True)
class StagedFile:
    """A complete, fsynced file in the staging folder, ready for ``ContentStore.commit``."""

    path: Path
    format: LocalFormat
    size_bytes: int
    sha256: str
    page_names: tuple[str, ...]
    page_count: int | None


@dataclass(frozen=True)
class RecoveryReport:
    completed_adds: int = 0
    completed_deletes: int = 0
    requeued_units: tuple[str, ...] = ()  # an 'add' whose file vanished: its download job runs again
    strays: tuple[str, ...] = ()  # rel_paths under library/ with no row: reported, never deleted
    failed: int = 0  # ops that raised and stay pending (logged)


class StorageUnavailable(Exception):
    """The content (or backup) root is not mounted: nothing is written, nothing is deleted (INV-18)."""


class StorageFull(Exception):
    """Free space on the content disk is below the household floor."""


class CbzInvalid(Exception):
    """A CBZ was refused; ``reason`` is a stable token the importer maps to ``IMPORT_INVALID``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@runtime_checkable
class ContentStore(Protocol):
    """What the download engine, the readers and the importer see of the content disk (plan 4.3).

    Implemented by ``files.content.ContentStoreImpl`` (P3-1) and by ``tests.fakes.content_store.FakeContentStore``.
    """

    def status(self) -> RootStatus: ...
    def staging_dir(self, job_id: str) -> Path:
        """``{content}/.oneshelf/staging/{job_id}/``, created. Raises ``StorageUnavailable``."""
        ...

    def discard_staging(self, job_id: str) -> None: ...
    def ensure_space(self, need_bytes: int) -> None:
        """Raises ``StorageFull`` when ``need_bytes`` would leave less than the household floor free."""
        ...

    def commit(
        self,
        conn: sqlite3.Connection | Any,
        staged: StagedFile,
        *,
        unit_id: str,
        target_rel: str,
        origin: Origin,
    ) -> LocalFile:
        """Journal 'add', move into place, insert the row, then ``LocalIndex.put`` (plan 4.3)."""
        ...

    def delete(self, conn: sqlite3.Connection | Any, unit_id: str) -> bool:
        """Journal 'delete' (``LocalIndex.remove`` first). False when the unit has no local file."""
        ...

    def path_of(self, entry: LocalFile) -> Path:
        """Absolute path of an entry; no I/O."""
        ...

    def recover(self, conn: sqlite3.Connection | Any) -> RecoveryReport:
        """Startup; idempotent (plan 4.3)."""
        ...


PageNames = Sequence[str]
