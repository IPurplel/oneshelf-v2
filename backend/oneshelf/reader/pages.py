"""Small helpers shared by the reader service and the fetcher."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class TtlMemo(Generic[T]):  # noqa: UP046  (kept simple for readability)
    """Thread-safe memo with a time-to-live; used for the per-unit row so a cached page opens no DB connection."""

    def __init__(self, ttl_s: float, clock: Callable[[], float]) -> None:
        self._ttl = ttl_s
        self._clock = clock
        self._lock = threading.Lock()
        self._data: dict[object, tuple[float, T]] = {}

    def get(self, key: object) -> T | None:
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if hit[0] < self._clock():
                del self._data[key]
                return None
            return hit[1]

    def put(self, key: object, value: T) -> None:
        with self._lock:
            if len(self._data) > 5000:
                self._data.clear()
            self._data[key] = (self._clock() + self._ttl, value)

    def pop(self, key: object) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
