"""FakeContentStore: the ContentStore protocol over a temp directory, in memory, for P3-2/P3-3/P3-4 (CONTRACT FILE).

No journal, no markers, no database writes: ``commit`` moves the staged file under ``root`` and puts the entry in
the ``LocalIndex``; ``delete`` does the reverse. Knobs a test can turn: ``set_state`` (an unmounted disk),
``free_bytes`` (a full disk), ``commits`` (what was committed, in order), ``fail_commit_with``.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from oneshelf.core import clock
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import (
    LocalFile,
    Origin,
    RecoveryReport,
    RootState,
    RootStatus,
    StagedFile,
    StorageFull,
    StorageUnavailable,
)
from oneshelf.settings import defaults

_BIG = 10**15


class FakeContentStore:
    def __init__(self, root: Path, index: LocalIndex, *, min_free_bytes: int | None = None) -> None:
        self.root = root
        self.index = index
        self.min_free_bytes = (
            defaults.CONTENT_MIN_FREE_BYTES_DEFAULT if min_free_bytes is None else min_free_bytes
        )
        self.free_bytes = _BIG
        self.commits: list[str] = []
        self.deletes: list[str] = []
        self.fail_commit_with: BaseException | None = None
        self._state: RootState = "ok"
        self.root.mkdir(parents=True, exist_ok=True)
        self.index.set_root_state("ok")

    # ---- knobs -----------------------------------------------------------------------------
    def set_state(self, state: RootState) -> None:
        self._state = state
        self.index.set_root_state(state)

    def _require_ok(self) -> None:
        if self._state != "ok":
            raise StorageUnavailable(self._state)

    # ---- ContentStore ----------------------------------------------------------------------
    def status(self) -> RootStatus:
        return RootStatus("content", self.root, self._state, "fake-root", self.free_bytes, _BIG)

    def staging_dir(self, job_id: str) -> Path:
        self._require_ok()
        d = self.root / defaults.CONTENT_STAGING_DIR / job_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def discard_staging(self, job_id: str) -> None:
        shutil.rmtree(self.root / defaults.CONTENT_STAGING_DIR / job_id, ignore_errors=True)

    def ensure_space(self, need_bytes: int) -> None:
        self._require_ok()
        if self.free_bytes - need_bytes < self.min_free_bytes:
            raise StorageFull(f"{need_bytes} bytes would leave less than the floor free")

    def commit(
        self,
        conn: Any,
        staged: StagedFile,
        *,
        unit_id: str,
        target_rel: str,
        origin: Origin,
    ) -> LocalFile:
        self._require_ok()
        if self.fail_commit_with is not None:
            raise self.fail_commit_with
        target = self.root / target_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged.path, target)
        entry = LocalFile(
            unit_id=unit_id,
            rel_path=target_rel,
            format=staged.format,
            size_bytes=staged.size_bytes,
            sha256=staged.sha256,
            page_names=tuple(staged.page_names),
            page_count=staged.page_count,
            origin=origin,
            created_at=clock.now_iso(),
        )
        self.index.put(entry)
        self.commits.append(unit_id)
        return entry

    def delete(self, conn: Any, unit_id: str) -> bool:
        self._require_ok()
        entry = self.index.get(unit_id)
        if entry is None:
            return False
        self.index.remove(unit_id)
        self.path_of(entry).unlink(missing_ok=True)
        self.deletes.append(unit_id)
        return True

    def path_of(self, entry: LocalFile) -> Path:
        return self.root / entry.rel_path

    def recover(self, conn: Any) -> RecoveryReport:
        return RecoveryReport()
