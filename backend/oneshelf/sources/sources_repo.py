"""SQL for the `sources` table (CONTRACT FILE)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock


@dataclass(frozen=True)
class SourceRow:
    id: str
    enabled: bool
    settings: dict[str, Any]
    updated_at: str


def list_sources(conn: Any) -> list[SourceRow]:
    rows = conn.execute("SELECT id, enabled, settings_json, updated_at FROM sources ORDER BY id").fetchall()
    return [
        SourceRow(r["id"], bool(r["enabled"]), json.loads(r["settings_json"]), r["updated_at"]) for r in rows
    ]


def ensure_source(conn: Any, source_id: str, default_settings: Mapping[str, Any]) -> None:
    """Insert the row if missing (enabled, default settings); never overwrites an existing row."""
    conn.execute(
        "INSERT OR IGNORE INTO sources(id, enabled, settings_json, updated_at) VALUES (?, 1, ?, ?)",
        (source_id, json.dumps(dict(default_settings)), clock.now_iso()),
    )


def update_source(
    conn: Any, source_id: str, *, enabled: bool | None, settings: Mapping[str, Any] | None
) -> None:
    if enabled is not None:
        conn.execute(
            "UPDATE sources SET enabled = ?, updated_at = ? WHERE id = ?",
            (1 if enabled else 0, clock.now_iso(), source_id),
        )
    if settings is not None:
        conn.execute(
            "UPDATE sources SET settings_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(dict(settings)), clock.now_iso(), source_id),
        )
