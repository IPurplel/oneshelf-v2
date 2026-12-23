"""The second lock on the monitoring page (ARCHITECTURE 4.7): the PIN again, on this browser, for a few minutes.

In memory only: a restart locks it. Not extended by use, so a page left open closes by itself."""

from __future__ import annotations

import threading
from datetime import datetime

from oneshelf.core import clock
from oneshelf.settings import defaults


class MonitorGate:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._opened: dict[str, datetime] = {}

    def open(self, token_hash: str) -> None:
        now = clock.now()
        with self._lock:
            self._opened = {t: at for t, at in self._opened.items() if self._fresh(at, now)}
            self._opened[token_hash] = now

    def close(self, token_hash: str) -> None:
        with self._lock:
            self._opened.pop(token_hash, None)

    def is_open(self, token_hash: str, *, session_pin_at: str | None) -> bool:
        """Not after the profile was left and entered again: the session then has a newer PIN time."""
        with self._lock:
            at = self._opened.get(token_hash)
        if at is None or session_pin_at is None or clock.from_iso(session_pin_at) > at:
            return False
        return self._fresh(at, clock.now())

    @staticmethod
    def _fresh(at: datetime, now: datetime) -> bool:
        return (now - at).total_seconds() <= defaults.MONITOR_UNLOCK_S
