"""In-memory TTL LRU for search answers (never persisted, never consulted for a URL query). PERF-CACHE-011."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable
from typing import Any

from oneshelf.core.text import normalize_key
from oneshelf.settings import defaults


def search_key(
    source_id: str, query: str, page: int, languages: Iterable[str], allowed: Iterable[str] | None
) -> tuple[Any, ...]:
    return (
        source_id,
        normalize_key(query),
        page,
        tuple(sorted(x.lower() for x in languages)),
        None if allowed is None else tuple(sorted(allowed)),
    )


class SearchCache:
    def __init__(
        self,
        *,
        ttl_s: float = defaults.SEARCH_CACHE_TTL_S,
        max_entries: int = defaults.SEARCH_CACHE_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl_s
        self._max = max_entries
        self._clock = clock
        self._data: OrderedDict[tuple[Any, ...], tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple[Any, ...]) -> Any | None:
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if self._clock() - hit[0] >= self._ttl:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return hit[1]

    def put(self, key: tuple[Any, ...], value: Any) -> None:
        with self._lock:
            self._data[key] = (self._clock(), value)
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    def clear_source(self, source_id: str) -> None:
        with self._lock:
            for k in [k for k in self._data if k[0] == source_id]:
                del self._data[k]

    def __len__(self) -> int:
        return len(self._data)
