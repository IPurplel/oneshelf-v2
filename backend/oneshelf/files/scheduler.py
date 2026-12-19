"""The nightly backup scheduler thread (STUB: P3-5; plan 6 P3-5).

Contract for the app wiring: ``BackupScheduler(config, roots)``; ``start()`` / ``stop()``; ``run_now() -> bool``
(False when one is already running); ``state()`` for E56.
"""

from __future__ import annotations

from oneshelf.config import Config
from oneshelf.files.storage import StorageRoots


class BackupScheduler:
    def __init__(self, config: Config, roots: StorageRoots) -> None:
        raise NotImplementedError("P3-5")

    def start(self) -> None:
        raise NotImplementedError("P3-5")

    def stop(self) -> None:
        raise NotImplementedError("P3-5")

    def run_now(self) -> bool:
        raise NotImplementedError("P3-5")
