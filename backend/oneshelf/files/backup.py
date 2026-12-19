"""Online database backup with retention (STUB: P3-5; plan 6 P3-5).

``run_backup(config, roots) -> BackupItem`` writes ``oneshelf-YYYYMMDD-HHMMSS.db`` + sidecar into the backup root.
"""

from __future__ import annotations

from oneshelf.api.schemas import BackupItem
from oneshelf.config import Config
from oneshelf.files.storage import StorageRoots


def run_backup(config: Config, roots: StorageRoots) -> BackupItem:
    raise NotImplementedError("P3-5")
