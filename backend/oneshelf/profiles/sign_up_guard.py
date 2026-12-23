"""How fast accounts may be made (ARCHITECTURE 4.6): sliding windows in memory, per client address and for everyone.

Every request that reaches the password hash counts as a try, so the endpoint can be used neither to fill the server
with accounts nor to look usernames up at speed. A restart clears the counters; ``SIGN_UP_MAX_ACCOUNTS`` does not
depend on them.
"""

from __future__ import annotations

import math
import threading
from collections import deque

from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.settings import defaults

_HOUR, _DAY = 3600.0, 86400.0


class SignUpGuard:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tries: dict[str, deque[float]] = {}
        self._made: dict[str, deque[float]] = {}
        self._all_tries: deque[float] = deque()

    def admit(self, client: str) -> None:
        """Count one try, before any expensive work; 429 SIGN_UP_LOCKED when a limit is reached."""
        now = clock.now().timestamp()
        with self._lock:
            for table, span in ((self._tries, _HOUR), (self._made, _DAY)):
                for key in [k for k, q in table.items() if not q or q[-1] <= now - span]:
                    del table[key]
            waits = [
                self._wait(self._tries.get(client), now, _HOUR, defaults.SIGN_UP_TRIES_PER_CLIENT_HOUR),
                self._wait(self._made.get(client), now, _DAY, defaults.SIGN_UPS_PER_CLIENT_DAY),
                self._wait(self._all_tries, now, _HOUR, defaults.SIGN_UP_TRIES_HOUR),
            ]
            if not any(waits):
                self._tries.setdefault(client, deque()).append(now)
                self._all_tries.append(now)
                return
        raise ApiError(
            429, "SIGN_UP_LOCKED", "too many new accounts; try again later", retry_after=math.ceil(max(waits))
        )

    def made(self, client: str) -> None:
        with self._lock:
            self._made.setdefault(client, deque()).append(clock.now().timestamp())

    @staticmethod
    def _wait(times: deque[float] | None, now: float, span: float, limit: int) -> float:
        if times is None:
            return 0.0
        while times and times[0] <= now - span:
            times.popleft()
        return times[0] + span - now if len(times) >= limit else 0.0
