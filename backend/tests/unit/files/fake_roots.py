"""A StorageRoots stand-in for the backup tests (P3-1's real class is not needed to test a backup)."""

from __future__ import annotations

from pathlib import Path

from oneshelf.files.types import RootKind, RootState, RootStatus


class FakeRoots:
    def __init__(self, backup_dir: Path, state: RootState = "ok") -> None:
        self.backup_dir = backup_dir
        self.state: RootState = state

    def status(self, kind: RootKind) -> RootStatus:
        assert kind == "backup"
        return RootStatus("backup", self.backup_dir, self.state, "r1", None, None)
