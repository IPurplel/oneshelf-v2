"""Parsed copies of small JSON cache entries (EPUB manifests, page descriptors): one request reads the same one
several times, and planning a chapter's prefetch reads it once per page."""

from __future__ import annotations

import json
import threading
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from oneshelf.core.diskcache import DiskCache
from oneshelf.settings import defaults


class ParsedEntries[T]:
    """``get`` looks the bytes up in the cache every time and uses the parsed copy only when it was made from those
    same bytes, so an evicted or replaced entry is never answered from here. Bounded in entries and in the size of
    one. The value is shared between threads: callers read it and never change it."""

    def __init__(self, cache: DiskCache, parse: Callable[[Any], T]) -> None:
        self._cache = cache
        self._parse = parse
        self._lock = threading.Lock()
        self._kept: OrderedDict[str, tuple[bytes, T]] = OrderedDict()

    def get(self, key: str) -> T | None:
        """None when the entry is absent or is not what ``parse`` expects."""
        got = self._cache.get(key)
        raw = got.data if got is not None else None
        with self._lock:
            kept = self._kept.pop(key, None)
            if raw is None:
                return None
            if kept is not None and kept[0] == raw:  # the same object on a RAM hit: no comparison of contents
                self._kept[key] = kept
                return kept[1]
        try:
            value = self._parse(json.loads(raw))
        except (KeyError, TypeError, ValueError):
            return None
        if len(raw) <= defaults.PARSED_ENTRY_MAX_BYTES:
            with self._lock:
                self._kept[key] = (raw, value)
                while len(self._kept) > defaults.PARSED_ENTRIES:
                    self._kept.popitem(last=False)
        return value
