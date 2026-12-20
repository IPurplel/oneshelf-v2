"""Online database backup with retention (plan 6 P3-5, ARCHITECTURE 8.7).

``run_backup(config, roots)`` copies the live database with the SQLite online-backup API in small steps (a dedicated
read connection: a writer is never blocked, WAL readers do not block writers), removes the sessions from the copy,
checks it, and publishes ``oneshelf-YYYYMMDD-HHMMSS.db`` plus a ``.json`` sidecar in the backup root. ``synchronous``
is untouched everywhere. Retention runs only after a success and only ever deletes files that match the name pattern
and have a sidecar.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from oneshelf.api.schemas import BackupItem
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db import migrate as migrate_mod
from oneshelf.db.connection import connect
from oneshelf.files import household_repo
from oneshelf.files.household_repo import FilesSettings
from oneshelf.files.storage import StorageRoots
from oneshelf.files.types import StorageFull, StorageUnavailable
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.backup")

_NAME = re.compile(r"^oneshelf-(\d{8})-(\d{6})\.db$")


class BackupFailed(Exception):
    """The copy did not pass its checks; nothing was published."""


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _fsync_file(path: Path) -> None:
    with open(path, "rb") as f:
        os.fsync(f.fileno())


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _integrity_ok(conn: sqlite3.Connection) -> bool:
    rows = conn.execute("PRAGMA integrity_check").fetchall()
    return len(rows) == 1 and rows[0][0] == "ok"


def latest_schema_version() -> int:
    return max((v for v, _, _ in migrate_mod._available()), default=0)


def _name_time(name: str) -> datetime | None:
    m = _NAME.match(name)
    if not m:
        return None
    return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=clock.now().tzinfo)


# ---- listing and retention ----------------------------------------------------------------------------------
def _read_sidecar(directory: Path, name: str) -> dict[str, Any] | None:
    try:
        data = json.loads((directory / (name[:-3] + ".json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("created_at"), str):
        return None
    return data


def list_backups(directory: Path) -> list[BackupItem]:
    """Backups that have a sidecar, newest first. ``verified``: the file still has the size the sidecar recorded."""
    try:
        names = sorted((p.name for p in directory.iterdir() if _NAME.match(p.name)), reverse=True)
    except OSError:
        return []
    items: list[BackupItem] = []
    for name in names:
        side = _read_sidecar(directory, name)
        if side is None:
            continue
        try:
            size = (directory / name).stat().st_size
        except OSError:
            continue
        items.append(
            BackupItem(
                name=name,
                created_at=side["created_at"],
                size_bytes=size,
                schema_version=int(side.get("schema_version", 0)),
                verified=size == side.get("size_bytes"),
            )
        )
    return items


def choose_keep(
    entries: Iterable[tuple[str, datetime]], *, keep_daily: int, keep_weekly: int, newest_verified: str | None
) -> set[str]:
    """Daily: the newest backup of each of the newest ``keep_daily`` days. Weekly: of the rest, the newest backup of
    each of the newest ``keep_weekly`` ISO weeks. The newest verified backup is always kept."""
    ordered = sorted(entries, key=lambda e: e[1], reverse=True)
    keep: set[str] = set()
    days: list[Any] = []
    for name, when in ordered:
        day = when.date()
        if day in days:
            continue
        if len(days) >= keep_daily:
            break
        days.append(day)
        keep.add(name)
    weeks: list[Any] = []
    for name, when in ordered:
        if name in keep or when.date() in days:
            continue
        week = tuple(when.isocalendar()[:2])
        if week in weeks:
            continue
        if len(weeks) >= keep_weekly:
            break
        weeks.append(week)
        keep.add(name)
    if newest_verified is not None:
        keep.add(newest_verified)
    return keep


def prune(directory: Path, settings: FilesSettings, *, protect: str | None = None) -> list[str]:
    items = list_backups(directory)
    entries = [(i.name, clock.from_iso(i.created_at)) for i in items]
    newest_verified = next((i.name for i in items if i.verified), None)
    keep = choose_keep(
        entries,
        keep_daily=settings.keep_daily,
        keep_weekly=settings.keep_weekly,
        newest_verified=newest_verified,
    )
    if protect is not None:  # the backup just made is never pruned, whatever the wall clock says
        keep.add(protect)
    removed: list[str] = []
    for name, _ in entries:
        if name in keep:
            continue
        for p in (directory / name, directory / (name[:-3] + ".json")):
            p.unlink(missing_ok=True)
        removed.append(name)
    if removed:
        _fsync_dir(directory)
    return removed


# ---- the backup ---------------------------------------------------------------------------------------------
def run_backup(config: Config, roots: StorageRoots, *, settings: FilesSettings | None = None) -> BackupItem:
    status = roots.status("backup")
    if status.state == "unadopted":
        roots.ensure_marker("backup")  # first use: the root is adopted, so a later wrong disk is recognised
        status = roots.status("backup")
    if status.state == "unavailable":
        raise StorageUnavailable("backup root is not available")
    directory = status.path
    if settings is None:
        conn = connect(config.db_path)
        try:
            settings = household_repo.get_files_settings(conn)
        finally:
            conn.close()
    directory.mkdir(parents=True, exist_ok=True)
    live_size = sum(p.stat().st_size for p in (config.db_path, Path(f"{config.db_path}-wal")) if p.exists())
    if shutil.disk_usage(directory).free < live_size:
        raise StorageFull("not enough free space for a backup")
    for stale in directory.glob("oneshelf-*.db.part"):  # a crashed earlier run; ours by name
        stale.unlink(missing_ok=True)

    created = clock.now()
    while (directory / f"oneshelf-{created:%Y%m%d-%H%M%S}.db").exists():
        created += timedelta(seconds=1)  # two runs within one second
    name = f"oneshelf-{created:%Y%m%d-%H%M%S}.db"
    part = directory / (name + ".part")
    final = directory / name
    try:
        schema_version = _copy_database(config.db_path, part)
        _fsync_file(part)
        size = part.stat().st_size
        digest = _sha256(part)
        os.replace(part, final)
        _fsync_dir(directory)
        side = directory / (name[:-3] + ".json")
        tmp = directory / (name[:-3] + ".json.tmp")
        tmp.write_text(
            json.dumps(
                {
                    "name": name,
                    "size_bytes": size,
                    "sha256": digest,
                    "schema_version": schema_version,
                    "created_at": clock.to_iso(created),
                }
            ),
            encoding="utf-8",
        )
        _fsync_file(tmp)
        os.replace(tmp, side)
        _fsync_dir(directory)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    prune(directory, settings, protect=name)
    return BackupItem(
        name=name,
        created_at=clock.to_iso(created),
        size_bytes=size,
        schema_version=schema_version,
        verified=True,
    )


class _Restarted(Exception):
    """The live database changed under a stepped backup (SQLite restarts the copy from page 1)."""


def _step_copy(src: sqlite3.Connection, dest: Path) -> sqlite3.Connection:
    dst = sqlite3.connect(dest, isolation_level=None)
    restarts = 0
    last_remaining = -1

    def progress(status: int, remaining: int, total: int) -> None:
        nonlocal restarts, last_remaining
        if last_remaining >= 0 and remaining > last_remaining:
            restarts += 1
            if restarts > defaults.BACKUP_MAX_STEPPED_RESTARTS:
                raise _Restarted
        last_remaining = remaining

    try:
        src.backup(
            dst, pages=defaults.BACKUP_STEP_PAGES, sleep=defaults.BACKUP_STEP_SLEEP_S, progress=progress
        )
    except BaseException:
        dst.close()
        dest.unlink(missing_ok=True)
        raise
    return dst


def _copy_database(source: Path, dest: Path) -> int:
    src = connect(source)  # a dedicated connection: the request path's connections are never used
    dst: sqlite3.Connection | None = None
    try:
        try:
            dst = _step_copy(src, dest)
        except (_Restarted, sqlite3.Error):
            # busy database: copy one consistent WAL snapshot in a single pass (readers never block writers)
            dst = sqlite3.connect(dest, isolation_level=None)
            src.backup(dst)
        dst.execute("PRAGMA journal_mode=DELETE")
        dst.execute("DELETE FROM sessions")  # INV-19: no session token (hash) leaves the live database
        dst.execute("VACUUM")  # free pages would still hold the deleted rows
        if not _integrity_ok(dst):
            raise BackupFailed("integrity_check failed on the copy")
        return migrate_mod.schema_version(dst)
    finally:
        if dst is not None:
            dst.close()
        src.close()


# ---- verification (CLI verify-backup, restore-backup) ----------------------------------------------------------
@dataclass(frozen=True)
class VerifyReport:
    ok: bool
    problems: tuple[str, ...]
    schema_version: int
    profiles: int
    shelf_entries: int
    progress_rows: int


def verify_backup_file(path: Path) -> VerifyReport:
    """Opens a COPY of ``path`` in a temp dir (the file itself is never opened, so a read-only backup disk is fine)."""
    problems: list[str] = []
    if not path.is_file():
        return VerifyReport(False, ("no such file",), 0, 0, 0, 0)
    side = _read_sidecar(path.parent, path.name) if _NAME.match(path.name) else None
    if side is not None and (
        side.get("size_bytes") != path.stat().st_size or side.get("sha256") != _sha256(path)
    ):
        problems.append("the file does not match its sidecar (size or sha256)")
    version = profiles = shelf = progress = 0
    with tempfile.TemporaryDirectory(prefix="oneshelf-verify-") as tmp:
        copy = Path(tmp) / "copy.db"
        shutil.copyfile(path, copy)
        try:
            conn = sqlite3.connect(copy)
        except sqlite3.Error as e:
            return VerifyReport(False, (f"cannot open: {e}",), 0, 0, 0, 0)
        try:
            try:
                if not _integrity_ok(conn):
                    problems.append("integrity_check failed")
                version = migrate_mod.schema_version(conn)
                if version > latest_schema_version():
                    problems.append(
                        f"schema version {version} is newer than this code ({latest_schema_version()})"
                    )
                profiles = conn.execute("SELECT count(*) FROM profiles").fetchone()[0]
                shelf = conn.execute("SELECT count(*) FROM shelf_entries").fetchone()[0]
                progress = conn.execute("SELECT count(*) FROM reading_state").fetchone()[0]
            except sqlite3.Error as e:
                problems.append(f"not an OneShelf database: {e}")
        finally:
            conn.close()
    return VerifyReport(not problems, tuple(problems), version, profiles, shelf, progress)
