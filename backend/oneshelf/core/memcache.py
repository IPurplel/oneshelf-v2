"""The RAM tier (ARCHITECTURE 8.4). Thread-safe byte-capped LRU; no I/O."""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from oneshelf.settings import defaults


@dataclass(frozen=True)
class MemEntry:
    data: bytes
    media_type: str


@dataclass
class NsStats:
    bytes: int = 0
    items: int = 0
    hits: int = 0
    misses: int = 0
    evictions: int = 0


@dataclass
class MemStats:
    total: NsStats = field(default_factory=NsStats)
    per_ns: dict[str, NsStats] = field(default_factory=dict)


class MemCache:
    def __init__(self, max_bytes: int, *, max_item_bytes: int = defaults.RAM_CACHE_MAX_ITEM_BYTES) -> None:
        self._max = max_bytes
        self._max_item = max_item_bytes
        self._lock = threading.Lock()
        self._data: OrderedDict[tuple[str, str], MemEntry] = OrderedDict()
        self._bytes = 0
        self._ns: dict[str, NsStats] = {}

    def _stat(self, ns: str) -> NsStats:
        st = self._ns.get(ns)
        if st is None:
            st = self._ns[ns] = NsStats()
        return st

    def get(self, ns: str, key: str) -> MemEntry | None:
        with self._lock:
            st = self._stat(ns)
            entry = self._data.get((ns, key))
            if entry is None or self._max <= 0:
                st.misses += 1
                return None
            self._data.move_to_end((ns, key))
            st.hits += 1
            return entry

    def put(self, ns: str, key: str, data: bytes, media_type: str) -> None:
        size = len(data)
        if self._max <= 0 or size > self._max_item or size > self._max:
            return
        with self._lock:
            self._drop((ns, key))
            self._data[(ns, key)] = MemEntry(data, media_type)
            self._bytes += size
            st = self._stat(ns)
            st.bytes += size
            st.items += 1
            while self._bytes > self._max and self._data:
                (ons, _), old = self._data.popitem(last=False)
                self._bytes -= len(old.data)
                ost = self._stat(ons)
                ost.bytes -= len(old.data)
                ost.items -= 1
                ost.evictions += 1

    def _drop(self, k: tuple[str, str]) -> None:
        old = self._data.pop(k, None)
        if old is not None:
            self._bytes -= len(old.data)
            st = self._stat(k[0])
            st.bytes -= len(old.data)
            st.items -= 1

    def contains(self, ns: str, key: str) -> bool:
        """Presence check that neither counts a hit/miss nor changes LRU order."""
        with self._lock:
            return self._max > 0 and (ns, key) in self._data

    def discard(self, ns: str, key: str) -> None:
        with self._lock:
            self._drop((ns, key))

    def stats(self) -> MemStats:
        with self._lock:
            per = {ns: NsStats(**vars(st)) for ns, st in self._ns.items()}
            total = NsStats(bytes=self._bytes, items=len(self._data))
            for st in per.values():
                total.hits += st.hits
                total.misses += st.misses
                total.evictions += st.evictions
            return MemStats(total=total, per_ns=per)
