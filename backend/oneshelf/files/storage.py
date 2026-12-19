"""Storage roots, markers and the data-root guard (STUB: P3-1; plan 4.3 "Roots").

Contract for the app wiring: ``StorageRoots.open(config, conn)``; ``status(kind)``; ``adopt(kind)``;
``start_recheck(on_content_state)`` (daemon thread every ``ROOT_RECHECK_S``, pushing the content root's state);
``close()``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from oneshelf.config import Config
from oneshelf.files.types import RootKind, RootState, RootStatus


class StorageRoots:
    @classmethod
    def open(cls, config: Config, conn: Any) -> StorageRoots:
        raise NotImplementedError("P3-1")

    def status(self, kind: RootKind) -> RootStatus:
        raise NotImplementedError("P3-1")

    def adopt(self, kind: RootKind) -> RootStatus:
        raise NotImplementedError("P3-1")

    def start_recheck(self, on_content_state: Callable[[RootState], None]) -> None:
        raise NotImplementedError("P3-1")

    def close(self) -> None:
        raise NotImplementedError("P3-1")
