"""The content store: staging, journalled commit/delete, recovery (STUB: P3-1; plan 4.3).

The ``ContentStore`` protocol lives in ``files.types`` (a contract file) and is re-exported here.
``ContentStoreImpl(config, roots, local_index)`` implements it; P3-1 must not change the protocol.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from oneshelf.config import Config
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.storage import StorageRoots
from oneshelf.files.types import (
    ContentStore,
    LocalFile,
    Origin,
    RecoveryReport,
    RootStatus,
    StagedFile,
)

__all__ = ["ContentStore", "ContentStoreImpl"]


class ContentStoreImpl:
    def __init__(self, config: Config, roots: StorageRoots, local_index: LocalIndex) -> None:
        raise NotImplementedError("P3-1")

    def status(self) -> RootStatus:
        raise NotImplementedError("P3-1")

    def staging_dir(self, job_id: str) -> Path:
        raise NotImplementedError("P3-1")

    def discard_staging(self, job_id: str) -> None:
        raise NotImplementedError("P3-1")

    def ensure_space(self, need_bytes: int) -> None:
        raise NotImplementedError("P3-1")

    def commit(
        self, conn: Any, staged: StagedFile, *, unit_id: str, target_rel: str, origin: Origin
    ) -> LocalFile:
        raise NotImplementedError("P3-1")

    def delete(self, conn: Any, unit_id: str) -> bool:
        raise NotImplementedError("P3-1")

    def path_of(self, entry: LocalFile) -> Path:
        raise NotImplementedError("P3-1")

    def recover(self, conn: Any) -> RecoveryReport:
        raise NotImplementedError("P3-1")
