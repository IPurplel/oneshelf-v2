"""The disk tier (HDD) behind the RAM tier (CONTRACT FILE; ARCHITECTURE 8.4).

Files are ``root/ab/cd/<sha256(key)>``, written temp + rename with no fsync (the cache is disposable).
Lookups go by path, so they work before the background index scan finishes. Access times live in memory and
are flushed to file mtimes by ``sweep()`` only for touched entries, sorted by path. ``get`` never writes.

The media type of a file is not stored beside it; a disk hit sniffs it (image magic, ``%PDF-``, zip ->
epub, leading ``{``/``[`` -> json, else HTML). To make both tiers answer identically, ``put_bytes`` and
``put_file`` accept only a ``media_type`` equal to what the sniffer returns for the content
(``CACHEABLE_MEDIA_TYPES``, else ``ValueError``). P3 stores sanitised EPUB spine items as
``text/html; charset=utf-8``.

A namespace without a RAM tier (``mem=None``, e.g. ``books``) never loads the body: ``get`` stats the file and
reads 16 bytes to sniff, and returns ``CachedFile.data = None``; callers open ``path``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from oneshelf.core.memcache import MemCache
from oneshelf.settings import defaults


@dataclass(frozen=True)
class CachedFile:
    path: Path
    media_type: str
    size: int
    tier: Literal["ram", "disk"] = "disk"
    data: bytes | None = (
        None  # None for namespaces without a RAM tier (open ``path``) and for oversize put_file
    )
    disk_ms: float = 0.0


def sniff_media_type(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:4] == b"PK\x03\x04":
        return "application/epub+zip"
    if data[:1] in (b"{", b"["):
        return "application/json"
    return "text/html; charset=utf-8"


CACHEABLE_MEDIA_TYPES: frozenset[str] = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/gif",
        "image/webp",
        "application/pdf",
        "application/epub+zip",
        "application/json",
        "text/html; charset=utf-8",
    }
)


def _check_media_type(head: bytes, media_type: str) -> None:
    sniffed = sniff_media_type(head)
    if media_type != sniffed:
        raise ValueError(f"media_type {media_type!r} does not match the content ({sniffed!r})")


class DiskCache:
    def __init__(
        self,
        root: Path,
        max_bytes: int,
        *,
        mem: MemCache | None = None,
        ns: str = "",
        min_age_s: int = defaults.CACHE_MIN_AGE_BEFORE_EVICT_S,
        clock: Callable[[], float] = time.time,
        offline_dir: Path | None = None,
        offline_max_bytes: int = defaults.BOOK_OFFLINE_MAX_BYTES,
    ) -> None:
        self._root = root
        self._offline_dir = offline_dir
        self._offline_max = offline_max_bytes
        # key -> (path, size); LRU (oldest first). Files put while the disk tier is off; bounded.
        self._offline: OrderedDict[str, tuple[Path, int]] = OrderedDict()
        self._offline_bytes = 0
        self._max = max_bytes
        self._mem = mem
        self._ns = ns
        self._min_age = min_age_s
        self._clock = clock
        self._lock = threading.Lock()
        # hash -> [size, last_access]; OrderedDict order = LRU (oldest first)
        self._index: OrderedDict[str, list[float]] = OrderedDict()
        self._bytes = 0
        self._touched: set[str] = set()
        self._scanned = False
        self._disk_on = True
        self._started = time.time()
        root.mkdir(parents=True, exist_ok=True)
        self._clear_offline_dir()  # leftovers of a previous run

    # ---- the disk tier switch --------------------------------------------------------------
    @property
    def disk_enabled(self) -> bool:
        return self._disk_on

    def set_disk_enabled(self, on: bool) -> None:
        """Off while the cache root is unavailable (INV-18 for the cache disk): reads see only the RAM tier, puts
        keep the RAM copy and write nothing, sweeps do nothing. Turning it on again brings the disk copies back."""
        self._disk_on = on
        if on:
            self._drop_offline()

    def _clear_offline_dir(self) -> None:
        if self._offline_dir is not None:
            shutil.rmtree(self._offline_dir, ignore_errors=True)

    def _drop_offline(self) -> None:
        with self._lock:
            self._offline.clear()
            self._offline_bytes = 0
        self._clear_offline_dir()

    def _offline_get(self, key: str) -> CachedFile | None:
        with self._lock:
            got = self._offline.get(key)
            if got is None:
                return None
            self._offline.move_to_end(key)
        path, size = got
        try:
            with path.open("rb") as f:
                media = sniff_media_type(f.read(16))
        except OSError:
            return None
        return CachedFile(path, media, size, "disk")

    def _offline_keep(self, key: str, path: Path, size: int) -> None:
        victims: list[Path] = []
        with self._lock:
            old = self._offline.pop(key, None)
            if old is not None:
                self._offline_bytes -= old[1]
                if old[0] != path:
                    victims.append(old[0])
            self._offline[key] = (path, size)
            self._offline_bytes += size
            while self._offline_bytes > self._offline_max and len(self._offline) > 1:
                _, (vp, vs) = self._offline.popitem(last=False)
                self._offline_bytes -= vs
                victims.append(vp)
        for v in victims:
            v.unlink(missing_ok=True)

    # ---- paths -----------------------------------------------------------------------------
    @staticmethod
    def _hash(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    def _path(self, h: str) -> Path:
        return self._root / h[:2] / h[2:4] / h

    def path_for_new(self, key: str) -> Path:
        if not self._disk_on and self._offline_dir is not None:  # never write under an unavailable root
            off = self._offline_dir
            off.mkdir(parents=True, exist_ok=True)
            return off / f"{self._hash(key)[:16]}-{uuid.uuid4().hex}"
        tmp = self._root / ".tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        return tmp / f"{self._hash(key)[:16]}-{uuid.uuid4().hex}"

    # ---- index -----------------------------------------------------------------------------
    def start_index_scan(self) -> threading.Thread:
        t = threading.Thread(target=self._scan, name=f"diskcache-scan-{self._ns}", daemon=True)
        t.start()
        return t

    def _clear_tmp(self) -> None:
        """Remove what a killed run left half written (a book can be 512 MB): nothing else ever looks at it. A file
        of this run is newer than the cache itself."""
        with contextlib.suppress(OSError):
            for entry in list(os.scandir(self._root / ".tmp")):
                with contextlib.suppress(OSError):
                    if entry.stat().st_mtime < self._started - 1:
                        os.unlink(entry)

    def _scan(self) -> None:
        self._clear_tmp()
        found: list[tuple[float, str, int]] = []
        for dirpath, dirnames, filenames in os.walk(self._root):
            if Path(dirpath) == self._root:
                dirnames[:] = [d for d in dirnames if d != ".tmp"]
            for name in filenames:
                try:
                    st = os.stat(os.path.join(dirpath, name))
                except OSError:
                    continue
                found.append((st.st_mtime, name, st.st_size))
        found.sort()
        with self._lock:
            merged: OrderedDict[str, list[float]] = OrderedDict()
            for mtime, h, size in found:
                if h not in self._index:
                    merged[h] = [size, mtime]
            for h, v in self._index.items():  # entries touched during the scan are the most recent
                merged[h] = v
            self._index = merged
            self._bytes = int(sum(v[0] for v in merged.values()))
            self._scanned = True

    def _record(self, h: str, size: int) -> None:
        old = self._index.pop(h, None)
        if old is not None:
            self._bytes -= int(old[0])
        self._index[h] = [size, self._clock()]
        self._bytes += size
        self._touched.add(h)

    def index_size(self) -> int:
        with self._lock:
            return len(self._index)

    def total_bytes(self) -> int:
        with self._lock:
            return self._bytes

    # ---- reads -----------------------------------------------------------------------------
    def get(self, key: str, *, promote: bool = True) -> CachedFile | None:
        """``promote=False`` (the download engine): a disk hit is neither copied into the RAM tier nor counted as a
        recent use, so a downloaded series does not flush what the reader is using."""
        h = self._hash(key)
        path = self._path(h)
        if self._mem is not None:
            hit = self._mem.get(self._ns, key)
            if hit is not None:
                if promote:
                    with self._lock:
                        if h in self._index:
                            self._index[h][1] = self._clock()
                            self._index.move_to_end(h)
                            self._touched.add(h)
                return CachedFile(path, hit.media_type, len(hit.data), "ram", hit.data)
        if not self._disk_on:
            return self._offline_get(key)
        t0 = time.perf_counter()
        data: bytes | None = None
        try:
            if self._mem is None:  # no RAM tier: never load the body (books can be 300 MB)
                with path.open("rb") as f:
                    head = f.read(16)
                    size = os.fstat(f.fileno()).st_size
                media = sniff_media_type(head)
            else:
                data = path.read_bytes()
                size = len(data)
                media = sniff_media_type(data)
        except FileNotFoundError:
            # removed behind our back (by hand, or a disk swap): forget it, so contains() says False and the
            # caller fetches it again instead of trusting a stale index entry until the next restart
            with self._lock:
                old = self._index.pop(h, None)
                if old is not None:
                    self._bytes -= int(old[0])
                self._touched.discard(h)
            return None
        disk_ms = (time.perf_counter() - t0) * 1000
        with self._lock:
            if h in self._index:
                if promote:
                    self._index[h][1] = self._clock()
                    self._index.move_to_end(h)
                    self._touched.add(h)
            else:  # found by path before/without the scan
                self._record(h, size)
        if promote and self._mem is not None and data is not None:
            self._mem.put(self._ns, key, data, media)
        return CachedFile(path, media, size, "disk", data, disk_ms)

    def contains(self, key: str) -> bool:
        if self._mem is not None and self._mem.contains(self._ns, key):
            return True
        if not self._disk_on:
            with self._lock:
                return key in self._offline
        h = self._hash(key)
        with self._lock:
            if self._scanned:  # the index is authoritative once the scan has finished: no stat
                return h in self._index
        return self._path(h).is_file()

    def contains_known(self, key: str) -> bool | None:
        """Like ``contains`` but never touches the disk: True/False when RAM or the index can answer, ``None`` while
        the startup scan is still walking the disk and the key is not known yet. Request threads use this."""
        if self._mem is not None and self._mem.contains(self._ns, key):
            return True
        if not self._disk_on:
            with self._lock:
                return key in self._offline
        h = self._hash(key)
        with self._lock:
            if h in self._index:
                return True
            return False if self._scanned else None

    def get_json(self, key: str) -> Any | None:
        got = self.get(key)
        if got is None:
            return None
        try:
            return json.loads(got.data if got.data is not None else got.path.read_bytes())
        except (ValueError, OSError):
            return None

    # ---- writes ----------------------------------------------------------------------------
    def _write(self, key: str, data: bytes) -> tuple[str, Path]:
        h = self._hash(key)
        dest = self._path(h)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path_for_new(key)
        tmp.write_bytes(data)
        os.replace(tmp, dest)
        return h, dest

    def put_bytes(self, key: str, data: bytes, media_type: str) -> CachedFile:
        _check_media_type(data[:16], media_type)
        if not self._disk_on:
            if self._mem is not None:
                self._mem.put(self._ns, key, data, media_type)
            return CachedFile(self._path(self._hash(key)), media_type, len(data), "ram", data)
        h, dest = self._write(key, data)
        with self._lock:
            self._record(h, len(data))
        if self._mem is not None:
            self._mem.put(self._ns, key, data, media_type)
        return CachedFile(dest, media_type, len(data), "disk", data)

    def put_json(self, key: str, value: Any) -> CachedFile:
        return self.put_bytes(key, json.dumps(value, ensure_ascii=False).encode(), "application/json")

    def put_file(self, key: str, src: Path, media_type: str) -> CachedFile:
        with src.open("rb") as f:
            _check_media_type(f.read(16), media_type)
        if not self._disk_on:  # the caller's file stays where it is; only a small body is kept in RAM
            size = src.stat().st_size
            data_off: bytes | None = None
            if self._mem is not None and size <= defaults.RAM_CACHE_MAX_ITEM_BYTES:
                data_off = src.read_bytes()
                self._mem.put(self._ns, key, data_off, media_type)
            if self._offline_dir is not None and src.parent == self._offline_dir:
                self._offline_keep(key, src, size)  # a book downloaded while the cache disk is away
            return CachedFile(src, media_type, size, "ram" if data_off is not None else "disk", data_off)
        h = self._hash(key)
        dest = self._path(h)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.replace(src, dest)
        except OSError:  # different filesystem
            tmp = self.path_for_new(key)
            shutil.move(str(src), tmp)
            os.replace(tmp, dest)
        size = dest.stat().st_size
        with self._lock:
            self._record(h, size)
        data: bytes | None = None
        if self._mem is not None and size <= defaults.RAM_CACHE_MAX_ITEM_BYTES:
            data = dest.read_bytes()
            self._mem.put(self._ns, key, data, media_type)
        return CachedFile(dest, media_type, size, "disk", data)

    def evict(self, key: str) -> None:
        with self._lock:
            off = self._offline.pop(key, None)
            if off is not None:
                self._offline_bytes -= off[1]
        if off is not None:
            off[0].unlink(missing_ok=True)
        h = self._hash(key)
        if self._mem is not None:
            self._mem.discard(self._ns, key)
        with self._lock:
            old = self._index.pop(h, None)
            if old is not None:
                self._bytes -= int(old[0])
            self._touched.discard(h)
        self._path(h).unlink(missing_ok=True)

    # ---- maintenance -----------------------------------------------------------------------
    def sweep(self) -> int:
        """Flush touched access times to mtimes (path order), then evict LRU down to max_bytes."""
        if not self._disk_on:
            return 0
        with self._lock:
            touched = sorted(self._touched, key=lambda h: str(self._path(h)))
            stamps = {h: self._index[h][1] for h in touched if h in self._index}
            self._touched.clear()
        for h in touched:
            if h in stamps:
                with contextlib.suppress(OSError):
                    os.utime(self._path(h), (stamps[h], stamps[h]))
        freed = 0
        now = self._clock()
        with self._lock:
            victims: list[str] = []
            total = self._bytes
            for h, (size, last) in self._index.items():  # oldest first
                if total <= self._max:
                    break
                if now - last < self._min_age:
                    continue
                victims.append(h)
                total -= int(size)
            for h in victims:
                size = int(self._index.pop(h)[0])
                self._bytes -= size
                freed += size
                self._touched.discard(h)
        for h in victims:
            self._path(h).unlink(missing_ok=True)
        return freed
