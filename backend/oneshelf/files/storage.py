"""Storage roots, markers and the data-root guard (plan 4.3 "Roots"; ARCHITECTURE 8.4, 8.7, INV-18).

Each root (data, cache, content, backup) is a folder that holds a marker file ``{root_id, kind, install_id,
created_at}``; ``storage_roots`` remembers the ids. A root the database knows whose marker is missing or different
is **unavailable** (an unmounted disk shows an empty mount point): it is never written to and nothing in it, or
about it, is deleted. Roots are re-checked every ``ROOT_RECHECK_S`` on a daemon thread; ``status`` is a cached
state plus ``shutil.disk_usage`` and never writes.

``blocked_reason`` is the data-root guard: a new database (no profile) next to a content disk that belongs to
another install must not start as a fresh empty library. The app keeps ``/api/ready`` false while it is set.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.db.connection import connect, transaction
from oneshelf.files.types import RootKind, RootState, RootStatus, StorageUnavailable
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.storage")

KINDS: tuple[RootKind, ...] = ("data", "cache", "content", "backup")
_INSTALL_KEY = "install_id"


class AdoptRefused(Exception):
    """E51: the root is ok already, its folder is not empty, or the files it should hold are recorded (reason
    ``files_on_missing_disk``: connect the original disk instead). ``reason`` is a stable token."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def read_marker(path: Path) -> dict[str, str] | None:
    try:
        data = json.loads((path / defaults.ROOT_MARKER_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("root_id", "kind")):
        return None
    return {k: v for k, v in data.items() if isinstance(v, str)}


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_marker(path: Path, kind: str, root_id: str, install_id: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    body = json.dumps(
        {"root_id": root_id, "kind": kind, "install_id": install_id, "created_at": clock.now_iso()}
    ).encode()
    tmp = path / (defaults.ROOT_MARKER_NAME + ".tmp")
    with open(tmp, "wb") as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path / defaults.ROOT_MARKER_NAME)
    _fsync_dir(path)


def _is_empty(path: Path) -> bool:
    try:
        return not any(e.name != "lost+found" for e in path.iterdir())
    except FileNotFoundError:
        return True
    except OSError:
        return False


def _nearest_existing(path: Path) -> Path | None:
    for p in (path, *path.parents):
        if p.exists():
            return p
    return None


class StorageRoots:
    def __init__(self, config: Config) -> None:
        self._config = config
        self._paths: dict[RootKind, Path] = {
            "data": config.data_dir,
            "cache": config.cache_dir,
            "content": config.content_dir,
            "backup": config.backup_dir,
        }
        self._state: dict[RootKind, RootState] = dict.fromkeys(KINDS, "unadopted")
        self._ids: dict[RootKind, str | None] = dict.fromkeys(KINDS)
        self._known: dict[RootKind, str] = {}  # storage_roots rows
        self._lock = threading.RLock()
        self._listeners: list[Callable[[RootState], None]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.install_id: str = ""
        self.blocked_reason: str | None = None

    # ---- opening -----------------------------------------------------------------------------
    @classmethod
    def open(cls, config: Config, conn: Any) -> StorageRoots:
        self = cls(config)
        self._known = {
            r["kind"]: r["root_id"] for r in conn.execute("SELECT kind, root_id FROM storage_roots")
        }
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (_INSTALL_KEY,)).fetchone()
        db_install = row[0] if row else None
        profiles = int(conn.execute("SELECT count(*) FROM profiles").fetchone()[0])
        foreign = None
        for disk in ("content", "backup"):  # either disk can show that another install's library exists
            marker = read_marker(self._paths[disk])
            if marker and marker.get("install_id") and marker["install_id"] != db_install:
                foreign = marker["install_id"]
                break
        if foreign and profiles == 0:
            self.blocked_reason = (
                "the content or backup disk belongs to another install and this database is new and empty; "
                "the data disk may not be mounted. Mount it, or run `python -m oneshelf.cli adopt-root data` "
                "to start a new library on it"
            )
            log.error("data-root guard: %s", self.blocked_reason)
            self.install_id = db_install or ""
            self._refresh_all()
            return self
        if db_install:
            self.install_id = db_install
        else:
            self.install_id = new_id()
            conn.execute(
                "INSERT OR IGNORE INTO app_meta(key, value) VALUES (?, ?)", (_INSTALL_KEY, self.install_id)
            )
        for kind in ("data", "cache"):  # adopted at startup, even when non-empty (phase-2 upgrade)
            if kind not in self._known and read_marker(self._paths[kind]) is None:
                self._write_new(kind)
        self._refresh_all()
        return self

    # ---- state -------------------------------------------------------------------------------
    def _compute(self, kind: RootKind) -> tuple[RootState, str | None]:
        path = self._paths[kind]
        marker = read_marker(path)
        known = self._known.get(kind)
        if known is not None:
            if marker and marker["root_id"] == known and marker["kind"] == kind:
                return "ok", known
            return "unavailable", known
        if marker:
            if marker["kind"] == kind and self.install_id and marker.get("install_id") == self.install_id:
                self._record(kind, marker["root_id"])  # this install's own marker, row lost: re-learn it
                return "ok", marker["root_id"]
            return "unavailable", None  # somebody else's disk
        if self.blocked_reason is None and _is_empty(path):
            return "unadopted", None
        if kind in ("data", "cache") and self.blocked_reason is None:
            return "unadopted", None
        return "unavailable", None

    def _refresh_all(self) -> None:
        with self._lock:
            for kind in KINDS:
                self._state[kind], self._ids[kind] = self._compute(kind)

    def refresh(self) -> None:
        """Re-stat every marker and update the cached states only; the listeners run on the recheck thread."""
        self._refresh_all()

    def check(self, kind: RootKind) -> RootState:
        """Re-stat one root without writing anything (no marker, no row)."""
        with self._lock:
            self._refresh_one(kind)
            return self._state[kind]

    def recheck(self) -> None:
        """Re-stat every marker (one small read each) and tell the listeners the content state."""
        self._refresh_all()
        for fn in list(self._listeners):
            try:
                fn(self._state["content"])
            except Exception:
                log.warning("root listener failed", exc_info=True)

    def path(self, kind: RootKind) -> Path:
        return self._paths[kind]

    def status(self, kind: RootKind) -> RootStatus:
        state, root_id = self._state[kind], self._ids[kind]
        free = total = None
        if state != "unavailable":
            near = _nearest_existing(self._paths[kind])
            if near is not None:
                try:
                    usage = shutil.disk_usage(near)
                    free, total = usage.free, usage.total
                except OSError:
                    pass
        return RootStatus(kind, self._paths[kind], state, root_id, free, total)

    # ---- writes (markers and rows; never into an unavailable root) ----------------------------
    def _record(self, kind: RootKind, root_id: str) -> None:
        conn = connect(self._config.db_path)
        try:
            with transaction(conn):
                conn.execute(
                    "INSERT INTO storage_roots(kind, root_id, adopted_at) VALUES (?,?,?)"
                    " ON CONFLICT(kind) DO UPDATE SET root_id = excluded.root_id, adopted_at = excluded.adopted_at",
                    (kind, root_id, clock.now_iso()),
                )
        finally:
            conn.close()
        self._known[kind] = root_id

    def _write_new(self, kind: RootKind) -> None:
        root_id = new_id()
        write_marker(self._paths[kind], kind, root_id, self.install_id)
        self._record(kind, root_id)

    def _nested_in_content(self) -> bool:
        return self._paths["backup"].is_relative_to(self._paths["content"])

    def ensure_marker(self, kind: RootKind) -> None:
        """First use of content/backup: write the marker into an *unadopted* root. Raises ``StorageUnavailable``
        for an unavailable root (or a blocked install): never writes there."""
        with self._lock:
            if self.blocked_reason is not None:
                raise StorageUnavailable("blocked")
            if kind == "backup" and self._nested_in_content():
                self.ensure_marker("content")
            self._refresh_one(kind)
            state = self._state[kind]
            if state == "ok":
                return
            if state != "unadopted":
                raise StorageUnavailable(kind)
            self._write_new(kind)
            self._refresh_one(kind)

    def _refresh_one(self, kind: RootKind) -> None:
        self._state[kind], self._ids[kind] = self._compute(kind)

    def adopt(self, kind: RootKind) -> RootStatus:
        """E51 / ``adopt-root``: take a replacement folder as this root. Only from ``unavailable``/``unadopted``
        with an empty folder (the data root holds the database, so it is only checked for the guard)."""
        with self._lock:
            self._refresh_one(kind)
            if self._state[kind] == "ok":
                raise AdoptRefused("already_ok")
            path = self._paths[kind]
            if kind == "data":
                if self.blocked_reason is None and self._state[kind] != "unavailable":
                    raise AdoptRefused("not_needed")
                content_marker = read_marker(self._paths["content"])
                if content_marker and content_marker.get("install_id"):
                    self.install_id = content_marker["install_id"]
                elif not self.install_id:
                    self.install_id = new_id()
                conn = connect(self._config.db_path)
                try:
                    conn.execute(
                        "INSERT INTO app_meta(key, value) VALUES (?, ?)"
                        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (_INSTALL_KEY, self.install_id),
                    )
                finally:
                    conn.close()
                self.blocked_reason = None
            else:
                own = read_marker(path)
                if (
                    own
                    and own["kind"] == kind
                    and self.install_id
                    and own.get("install_id") == self.install_id
                ):
                    # the original disk (or a copy of it) of this install: take it back, whatever it holds
                    self._record(kind, own["root_id"])
                    self._refresh_all()
                    return self.status(kind)
                if not (
                    kind == "cache" and own is None
                ):  # a cache is disposable: adopt it even when not empty
                    if not _is_empty(path):
                        raise AdoptRefused("not_empty")
                    if (kind == "content" and self._content_is_recorded()) or (
                        kind == "backup" and kind in self._known
                    ):
                        raise AdoptRefused("files_on_missing_disk")
            if kind == "backup" and self._nested_in_content():
                self._refresh_one("content")
                if self._state["content"] != "ok":
                    raise AdoptRefused("content_unavailable")
            self._write_new(kind)
            self._refresh_all()
            return self.status(kind)

    def _content_is_recorded(self) -> bool:
        conn = connect(self._config.db_path)
        try:
            return (
                conn.execute("SELECT 1 FROM local_files LIMIT 1").fetchone() is not None
                or conn.execute("SELECT 1 FROM file_ops LIMIT 1").fetchone() is not None
            )
        finally:
            conn.close()

    # ---- background re-check -----------------------------------------------------------------
    def add_listener(self, fn: Callable[[RootState], None]) -> None:
        self._listeners.append(fn)

    def start_recheck(self, on_content_state: Callable[[RootState], None]) -> None:
        self._listeners.append(on_content_state)
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="storage-recheck", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(defaults.ROOT_RECHECK_S):
            try:
                self.recheck()
            except Exception:
                log.warning("storage recheck failed", exc_info=True)

    def close(self) -> None:
        self._stop.set()
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout=2)
