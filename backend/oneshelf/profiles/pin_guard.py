"""PIN lockout guard (ARCHITECTURE 4.4): failures counted per client address and per profile, in memory.

Thread-safe; the clock is injectable (keyword-only, late-bound so ``monkeypatch.setattr(clock, "now", ...)`` works).
Counters live in memory only: a restart clears them. Nothing here ever sees a PIN, only profile ids, client
addresses and the stored hash string (to notice a reset/change).
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.settings import defaults


@dataclass
class _Key:
    failures: list[datetime] = field(default_factory=list)
    locked_until: datetime | None = None
    level: int = 0  # consecutive lockouts; resets on success


class PinGuard:
    def __init__(self, *, now: Callable[[], datetime] | None = None) -> None:
        self._now: Callable[[], datetime] = now or (lambda: clock.now())
        self._lock = threading.Lock()
        self._clients: dict[str, _Key] = {}
        self._profiles: dict[str, _Key] = {}
        self._seen_hash: dict[str, str] = {}

    def check(self, profile_id: str, client: str, pin_hash_now: str) -> None:
        """Raise 429 PIN_LOCKED when the client or the profile is locked. A changed hash clears the profile key."""
        now = self._now()
        with self._lock:
            seen = self._seen_hash.get(profile_id)
            if seen is not None and seen != pin_hash_now:
                self._profiles.pop(profile_id, None)
            self._seen_hash[profile_id] = pin_hash_now
            waits = [
                (key.locked_until - now).total_seconds()
                for key in (self._clients.get(client), self._profiles.get(profile_id))
                if key is not None and key.locked_until is not None and key.locked_until > now
            ]
        if waits:
            raise ApiError(
                429,
                "PIN_LOCKED",
                "too many wrong PINs; try again later",
                retry_after=math.ceil(max(waits)),
                profile_id=profile_id,
            )

    def failure(self, profile_id: str, client: str) -> int:
        """Record a wrong PIN; returns attempts left (0 = a lockout just started)."""
        now = self._now()
        with self._lock:
            left_c = self._record(
                self._clients.setdefault(client, _Key()), now, defaults.PIN_MAX_FAILURES_PER_CLIENT
            )
            left_p = self._record(
                self._profiles.setdefault(profile_id, _Key()), now, defaults.PIN_MAX_FAILURES_PER_PROFILE
            )
        return min(left_c, left_p)

    @staticmethod
    def _record(key: _Key, now: datetime, limit: int) -> int:
        horizon = now.timestamp() - defaults.PIN_FAILURE_WINDOW_S
        key.failures = [t for t in key.failures if t.timestamp() > horizon]
        key.failures.append(now)
        if len(key.failures) < limit:
            return limit - len(key.failures)
        seconds = min(defaults.PIN_LOCKOUT_S * 2**key.level, defaults.PIN_LOCKOUT_MAX_S)
        key.level += 1
        key.failures = []
        key.locked_until = datetime.fromtimestamp(now.timestamp() + seconds, now.tzinfo)
        return 0

    def success(self, profile_id: str, client: str) -> None:
        with self._lock:
            self._clients.pop(client, None)
            self._profiles.pop(profile_id, None)
