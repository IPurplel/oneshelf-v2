"""One-shot RAM warm-up after a restart (ARCHITECTURE 8.2). Disk -> RAM only, never the network.

Runs on a daemon thread and returns it at once (readiness never waits). For each profile's first
``RAM_WARM_ON_START_UNITS`` "continue reading" units it promotes the descriptor and the saved page +-2 (or the
manifest and the saved spine item) if they are on disk, reading files in path order (PERF-DISK-002), and stops
once ``RAM_WARM_MAX_BYTES`` have been promoted.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from oneshelf.core.caches import Caches
from oneshelf.core.diskcache import DiskCache
from oneshelf.db.connection import connect
from oneshelf.files.local_index import LocalIndex
from oneshelf.progress import repo
from oneshelf.reader.epub import manifest_key, spine_key
from oneshelf.reader.local import LocalPages
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.reader.warm")

_QUALITIES = (
    "orig",
    "data",
    "data-saver",
)  # a descriptor key carries the quality; try each, absent ones cost a stat
_WINDOW = 2


class _Budget:
    def __init__(self, limit: int) -> None:
        self.left = limit

    def spend(self, n: int) -> bool:
        if self.left <= 0:
            return False
        self.left -= n
        return True


def _promote(cache: DiskCache, keys: list[str], budget: _Budget) -> list[tuple[str, Any]]:
    """Read ``keys`` in path order; return (key, CachedFile) for those promoted."""
    out: list[tuple[str, Any]] = []
    for key in sorted(set(keys), key=cache._hash):  # noqa: SLF001  (hash order == path order)
        if budget.left <= 0:
            break
        if not cache.contains(key):
            continue
        got = cache.get(key)  # promotes into the RAM tier
        if got is not None:
            budget.spend(got.size)
            out.append((key, got))
    return out


def _locator(raw: str | None) -> dict[str, Any]:
    try:
        v = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def _warm_local(
    targets: dict[str, dict[str, Any]], index: LocalIndex, pages: LocalPages, budget: _Budget
) -> set[str]:
    """Promote the saved page +-2 of local CBZ units from the content disk (a handful of reads, in page order).
    Returns the units handled here; they need no descriptor or page-cache promotion."""
    done: set[str] = set()
    for uid, loc in targets.items():
        entry = index.usable(uid)
        if entry is None or entry.format != "cbz":
            continue
        done.add(uid)
        saved = int(loc.get("page_index", 0)) if loc.get("type") == "pages" else 0
        for i in range(max(0, saved - _WINDOW), min(len(entry.page_names), saved + _WINDOW + 1)):
            if pages.cached(entry, i):
                continue
            try:
                got = pages.page(entry, i)
            except Exception:  # noqa: BLE001  (a missing or unreadable file never hurts a warm-up)
                break
            if not budget.spend(got.size):
                return done
    return done


def _run(
    db_path: Path,
    caches: Caches,
    local_index: LocalIndex | None = None,
    local_pages: LocalPages | None = None,
) -> None:
    budget = _Budget(defaults.RAM_WARM_MAX_BYTES)
    conn = connect(db_path)
    try:
        targets: dict[str, dict[str, Any]] = {}
        for pid in repo.profile_ids(conn):
            for row in repo.warm_targets(conn, pid, defaults.RAM_WARM_ON_START_UNITS):
                targets.setdefault(row["unit_id"], _locator(row["locator_json"]))
    finally:
        conn.close()
    if not targets:
        return
    local_done: set[str] = set()
    if local_index is not None and local_pages is not None:
        local_done = _warm_local(targets, local_index, local_pages, budget)
    # stage 1: descriptors / manifests (they say which page and spine keys exist)
    desc_keys = [f"desc:{u}:{q}" for u in targets if u not in local_done for q in (*_QUALITIES, "pdf")]
    page_keys: list[str] = []
    for key, got in _promote(caches.descriptors, desc_keys, budget):
        uid = key.split(":")[1]
        try:
            d = json.loads(got.data if got.data is not None else got.path.read_bytes())
        except (ValueError, OSError):
            continue
        loc = targets[uid]
        saved = int(loc.get("page_index", 0)) if loc.get("type") == "pages" else 0
        if key.endswith(":pdf"):
            version, quality, count = d["version"], f"pdf{defaults.PDF_RENDER_WIDTH}", int(d["page_count"])
        else:
            version, quality, count = d["version"], d["quality"], len(d["items"])
        page_keys += [
            f"page:{uid}:{version}:{quality}:{i}"
            for i in range(max(0, saved - _WINDOW), min(count, saved + _WINDOW + 1))
        ]
    _promote(caches.pages, page_keys, budget)
    # stage 2: EPUB manifests and the saved spine item
    book_keys: list[str] = []
    for uid, loc in targets.items():
        entry = local_index.usable(uid) if local_index is not None else None
        book_keys.append(manifest_key(uid, entry))  # a downloaded edition has its own keys
        if loc.get("type") == "epub":
            book_keys.append(spine_key(uid, int(loc.get("spine_index", 0)), entry))
    _promote(caches.book_html, book_keys, budget)


def warm_on_start(
    db_path: Path,
    caches: Caches,
    *,
    local_index: LocalIndex | None = None,
    local_pages: LocalPages | None = None,
) -> threading.Thread:
    def run() -> None:
        try:
            with_low_priority()
            _run(db_path, caches, local_index, local_pages)
        except Exception:  # noqa: BLE001  (a warm-up must never hurt the server)
            log.info("RAM warm-up skipped", exc_info=True)

    t = threading.Thread(target=run, name="reader-warm", daemon=True)
    t.start()
    return t


def with_low_priority() -> None:
    with contextlib.suppress(OSError, AttributeError):
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
