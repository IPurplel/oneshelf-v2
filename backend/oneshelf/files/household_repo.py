"""Owner-written household settings (CONTRACT FILE; plan 4.3, E55). Stored as one JSON value under key ``files``."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

from oneshelf.core import clock
from oneshelf.settings import defaults

_KEY = "files"


@dataclass(frozen=True)
class FilesSettings:
    backup_enabled: bool = True
    backup_time: str = defaults.BACKUP_TIME_DEFAULT  # HH:MM, server local time
    keep_daily: int = defaults.BACKUP_KEEP_DAILY_DEFAULT
    keep_weekly: int = defaults.BACKUP_KEEP_WEEKLY_DEFAULT
    downloads_paused: bool = False
    content_min_free_gib: int = defaults.CONTENT_MIN_FREE_BYTES_DEFAULT // defaults.GiB
    source_downloads: dict[str, bool] = field(default_factory=dict)  # overrides of SOURCE_DOWNLOADS_DEFAULT

    @property
    def content_min_free_bytes(self) -> int:
        return self.content_min_free_gib * defaults.GiB


_KNOWN = {f.name for f in fields(FilesSettings)}


def get_files_settings(conn: Any) -> FilesSettings:
    row = conn.execute("SELECT value_json FROM household_settings WHERE key = ?", (_KEY,)).fetchone()
    if row is None:
        return FilesSettings()
    try:
        stored = json.loads(row["value_json"])
    except ValueError:
        return FilesSettings()
    if not isinstance(stored, dict):
        return FilesSettings()
    return FilesSettings(**{k: v for k, v in stored.items() if k in _KNOWN})


def put_files_settings(conn: Any, settings: FilesSettings) -> None:
    conn.execute(
        "INSERT INTO household_settings(key, value_json, updated_at) VALUES (?,?,?)"
        " ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
        (_KEY, json.dumps(asdict(settings)), clock.now_iso()),
    )


def download_policy(settings: FilesSettings, source_id: str) -> Literal["allowed", "off", "never"]:
    """``never``: terms forbid permanent copies (not a setting). ``off``/``allowed``: the owner's override of the
    per-source default; a source with no default is off."""
    if source_id in defaults.DOWNLOADS_NEVER:
        return "never"
    allowed = settings.source_downloads.get(
        source_id, defaults.SOURCE_DOWNLOADS_DEFAULT.get(source_id, False)
    )
    return "allowed" if allowed else "off"


def source_download_allowed(settings: FilesSettings, source_id: str) -> bool:
    return download_policy(settings, source_id) == "allowed"
