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
    in_flight: int = 0  # attempts admitted by begin() and not yet settled


class Attempt:
    """One admitted PIN attempt (``PinGuard.begin``). Settle it exactly once with ``failed()`` or ``ok()``."""

    def __init__(self, guard: PinGuard, profile_id: str, client: str) -> None:
        self._guard, self._profile_id, self._client = guard, profile_id, client
        self._settled = False

    def failed(self) -> int:
        """Record the wrong PIN; returns attempts left (0 = a lockout just started)."""
        return self._guard._settle(self, ok=False)

    def ok(self) -> None:
        self._guard._settle(self, ok=True)

    def release(self) -> None:
        """Give the slot back without a verdict (the verifier itself blew up)."""
        self._guard._settle(self, ok=None)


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

    def begin(self, profile_id: str, client: str, pin_hash_now: str) -> Attempt:
        """Admit one attempt atomically, before scrypt runs (ARCHITECTURE 4.3/4.4).

        Raises 429 PIN_LOCKED when the client or the profile is locked, or when the failures in the window plus the
        attempts still inside scrypt already reach the limit; otherwise reserves a slot on both keys.
        """
        now = self._now()
        with self._lock:
            seen = self._seen_hash.get(profile_id)
            if seen is not None and seen != pin_hash_now:
                self._profiles.pop(profile_id, None)
            self._seen_hash[profile_id] = pin_hash_now
            ckey = self._clients.setdefault(client, _Key())
            pkey = self._profiles.setdefault(profile_id, _Key())
            waits = [
                (key.locked_until - now).total_seconds()
                for key in (ckey, pkey)
                if key.locked_until is not None and key.locked_until > now
            ]
            horizon = now.timestamp() - defaults.PIN_FAILURE_WINDOW_S
            full = any(
                sum(1 for t in key.failures if t.timestamp() > horizon) + key.in_flight >= limit
                for key, limit in (
                    (ckey, defaults.PIN_MAX_FAILURES_PER_CLIENT),
                    (pkey, defaults.PIN_MAX_FAILURES_PER_PROFILE),
                )
            )
            if not waits and not full:
                ckey.in_flight += 1
                pkey.in_flight += 1
                return Attempt(self, profile_id, client)
        if not waits:  # saturated by in-flight guesses: the lockout they will cause is not recorded yet
            waits = [float(defaults.PIN_LOCKOUT_S)]
        raise ApiError(
            429,
            "PIN_LOCKED",
            "too many wrong PINs; try again later",
            retry_after=math.ceil(max(waits)),
            profile_id=profile_id,
        )

    def _settle(self, attempt: Attempt, *, ok: bool | None) -> int:
        now = self._now()
        with self._lock:
            if attempt._settled:
                return 0
            attempt._settled = True
            ckey = self._clients.setdefault(attempt._client, _Key())
            pkey = self._profiles.setdefault(attempt._profile_id, _Key())
            ckey.in_flight = max(0, ckey.in_flight - 1)
            pkey.in_flight = max(0, pkey.in_flight - 1)
            if ok is None:
                return 0
            if ok:
                if ckey.in_flight == 0:
                    self._clients.pop(attempt._client, None)
                if pkey.in_flight == 0:
                    self._profiles.pop(attempt._profile_id, None)
                return 0
            left_c = self._record(ckey, now, defaults.PIN_MAX_FAILURES_PER_CLIENT)
            left_p = self._record(pkey, now, defaults.PIN_MAX_FAILURES_PER_PROFILE)
        return min(left_c, left_p)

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
