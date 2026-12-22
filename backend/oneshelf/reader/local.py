"""Local-first reading (INV-11, plan P3-3): CBZ pages from the content disk into the RAM tier.

``LocalPages.page`` never touches the network, the database or the disk cache: a RAM hit returns bytes, a miss
reads one member through an LRU of open zip handles (``LOCAL_OPEN_HANDLES``), validates it with
``core.imagecheck`` (header-only) and keeps it in the RAM tier namespace ``local_pages``.
"""

from __future__ import annotations

import threading
import zipfile
from collections import OrderedDict
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

from oneshelf.api.schemas import LocalState
from oneshelf.core import clock
from oneshelf.core.diskcache import CachedFile
from oneshelf.core.imagecheck import check_image
from oneshelf.core.memcache import MemCache
from oneshelf.files import cbz
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import LocalFile, StorageUnavailable
from oneshelf.library import catalog_read
from oneshelf.settings import defaults
from oneshelf.sources.base import PageDescriptor

NS = "local_pages"
LOCAL_QUALITY = "local"


class _HasPath(Protocol):
    def path_of(self, entry: LocalFile) -> Path: ...


def page_key(unit_id: str, version: str, index: int) -> str:
    return f"lpage:{unit_id}:{version}:{index}"


def local_state(index: LocalIndex | None, unit_id: str) -> LocalState:
    """``Unit.local``: ``ready`` with a usable file, ``unavailable`` when the entry exists but the root is not ok."""
    if index is None:
        return "none"
    entry = index.get(unit_id)
    if entry is None:
        return "none"
    return "ready" if index.usable(unit_id) is not None else "unavailable"


def local_unit_count(index: LocalIndex | None, unit_ids: Iterable[str]) -> int:
    """``Track.local_units``: units with a usable file (memory only)."""
    if index is None or len(index) == 0 or index.root_state != "ok":
        return 0
    return index.count(unit_ids)


def track_local_units(conn: Any, index: LocalIndex | None, track_id: str) -> int:
    """``Track.local_units`` for one track: one catalogue read, only when some usable file exists at all."""
    if index is None or len(index) == 0 or index.root_state != "ok":
        return 0
    return index.count(u.id for u in catalog_read.list_units(conn, track_id))


class _Handle:
    __slots__ = ("lock", "z")

    def __init__(self, z: zipfile.ZipFile) -> None:
        self.z = z
        self.lock = threading.Lock()  # a handle is never closed while a read is running on it


class LocalPages:
    def __init__(self, store: _HasPath, mem: MemCache) -> None:
        self._store = store
        self._mem = mem
        self._handles: OrderedDict[tuple[str, str], _Handle] = OrderedDict()
        self._lock = threading.Lock()
        self._descs: OrderedDict[tuple[str, str], PageDescriptor] = OrderedDict()

    # ---- descriptors (no I/O) --------------------------------------------------------------
    def descriptor(self, entry: LocalFile) -> PageDescriptor:
        key = (entry.unit_id, entry.version)
        with self._lock:
            got = self._descs.get(key)
            if got is not None:
                self._descs.move_to_end(key)
                return got
        desc = PageDescriptor(
            entry.unit_id, entry.version, LOCAL_QUALITY, tuple(entry.page_names), clock.now_iso()
        )
        with self._lock:
            self._descs[key] = desc
            while len(self._descs) > 64:
                self._descs.popitem(last=False)
        return desc

    # ---- pages -----------------------------------------------------------------------------
    def cached(self, entry: LocalFile, index: int) -> bool:
        return self._mem.contains(NS, page_key(entry.unit_id, entry.version, index))

    def peek(self, entry: LocalFile, index: int) -> CachedFile | None:
        hit = self._mem.get(NS, page_key(entry.unit_id, entry.version, index))
        if hit is None:
            return None
        return CachedFile(Path(), hit.media_type, len(hit.data), "ram", hit.data)

    def page(self, entry: LocalFile, index: int) -> CachedFile:
        hit = self.peek(entry, index)
        if hit is not None:
            return hit
        names = entry.page_names
        if not 0 <= index < len(names):
            raise IndexError(index)
        data = self._read(entry, names[index])
        info = check_image(data, max_bytes=defaults.PAGE_MAX_BYTES)
        self._mem.put(NS, page_key(entry.unit_id, entry.version, index), data, info.media_type)
        return CachedFile(Path(), info.media_type, len(data), "ram", data)

    def _read(self, entry: LocalFile, name: str) -> bytes:
        for attempt in (0, 1):
            h = self._handle(entry)
            with h.lock:
                try:
                    return cbz.read_member(h.z, name, max_bytes=defaults.PAGE_MAX_BYTES)
                except ValueError as e:
                    # a handle evicted (and closed) between lookup and read: retry once with a fresh one;
                    # a second failure is surfaced as invalid, never a 500
                    if attempt == 1:
                        raise cbz.CbzInvalid("unreadable") from e
        raise AssertionError("unreachable")  # pragma: no cover

    def _handle(self, entry: LocalFile) -> _Handle:
        path = self._store.path_of(entry)
        key = (str(path), entry.sha256)
        with self._lock:
            h = self._handles.get(key)
            if h is not None:
                self._handles.move_to_end(key)
                return h
        try:
            z = zipfile.ZipFile(path)  # outside the lock: opening reads the central directory from disk
        except FileNotFoundError as e:  # removed behind our back: the entry stays (INV-18)
            raise StorageUnavailable("content") from e
        except zipfile.BadZipFile as e:
            raise cbz.CbzInvalid("bad_zip") from e
        fresh = _Handle(z)
        evicted: list[_Handle] = []
        with self._lock:
            h = self._handles.get(key)
            if h is not None:  # another thread opened it first
                evicted.append(fresh)
            else:
                self._handles[key] = h = fresh
            while len(self._handles) > defaults.LOCAL_OPEN_HANDLES:
                evicted.append(self._handles.popitem(last=False)[1])
        for old in evicted:
            self._close(old)
        return h

    @staticmethod
    def _close(h: _Handle) -> None:
        with h.lock:
            h.z.close()

    def open_handles(self) -> int:
        with self._lock:
            return len(self._handles)

    def close(self) -> None:
        with self._lock:
            olds = list(self._handles.values())
            self._handles.clear()
        for h in olds:
            self._close(h)
