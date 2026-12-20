"""LocalIndex: ``local_files`` in memory (CONTRACT FILE; plan 4.3, ARCHITECTURE 8.7).

Readers ask it, never the database (P-7). ``get`` is a plain dict read with no lock (readers never iterate the dict, and a
single dict get/set is atomic), writers take a lock so two writers never interleave. ``usable`` is None unless the content root is ``ok``:
an unmounted disk makes local units *unavailable* but never forgets them (INV-18).
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from typing import Any

from oneshelf.files import content_repo
from oneshelf.files.types import LocalFile, RootState


class LocalIndex:
    def __init__(self, root_state: RootState = "ok") -> None:
        self._entries: dict[str, LocalFile] = {}
        self._state: RootState = root_state
        self._lock = threading.Lock()

    # ---- loading ---------------------------------------------------------------------------
    @classmethod
    def load(cls, conn: Any, root_state: RootState = "ok") -> LocalIndex:
        idx = cls(root_state)
        idx.reload(conn)
        return idx

    def reload(self, conn: Any) -> None:
        """Replace every entry with the database's rows (startup, after journal recovery)."""
        fresh = {f.unit_id: f for f in content_repo.list_local_files(conn)}
        with self._lock:
            self._entries = fresh

    # ---- reads (no lock) -------------------------------------------------------------------
    @property
    def root_state(self) -> RootState:
        return self._state

    def get(self, unit_id: str) -> LocalFile | None:
        return self._entries.get(unit_id)

    def usable(self, unit_id: str) -> LocalFile | None:
        """The entry, or None when it does not exist or the content root is not ``ok``."""
        if self._state != "ok":
            return None
        return self._entries.get(unit_id)

    def count(self, unit_ids: Iterable[str]) -> int:
        entries = self._entries
        return sum(1 for u in unit_ids if u in entries)

    def __len__(self) -> int:
        return len(self._entries)

    # ---- writes ----------------------------------------------------------------------------
    def put(self, entry: LocalFile) -> None:
        with self._lock:
            self._entries[entry.unit_id] = entry

    def remove(self, unit_id: str) -> None:
        with self._lock:
            self._entries.pop(unit_id, None)

    def set_root_state(self, state: RootState) -> None:
        self._state = state
