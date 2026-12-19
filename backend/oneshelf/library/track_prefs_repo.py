"""Per-profile preferred scanlation groups for a track (table ``track_preferences``, E44).

Every statement filters by ``profile_id`` (ARCHITECTURE 5.4). Writes do not commit; callers wrap them in
``with transaction(conn):``. Reads never write (P-7)."""

from __future__ import annotations

import json
from typing import Any

from oneshelf.core import clock


def get(conn: Any, profile_id: str, track_id: str) -> list[str]:
    row = conn.execute(
        "SELECT preferred_groups_json FROM track_preferences WHERE profile_id = ? AND track_id = ?",
        (profile_id, track_id),
    ).fetchone()
    if row is None:
        return []
    try:
        value = json.loads(row["preferred_groups_json"])
    except ValueError:
        return []
    return [g for g in value if isinstance(g, str)] if isinstance(value, list) else []


def put(conn: Any, profile_id: str, track_id: str, groups: list[str]) -> None:
    """Upsert; an empty list deletes the row (no preference is no row)."""
    if not groups:
        conn.execute(
            "DELETE FROM track_preferences WHERE profile_id = ? AND track_id = ?", (profile_id, track_id)
        )
        return
    conn.execute(
        "INSERT INTO track_preferences(profile_id, track_id, preferred_groups_json, updated_at)"
        " VALUES (?,?,?,?) ON CONFLICT(profile_id, track_id) DO UPDATE SET"
        " preferred_groups_json = excluded.preferred_groups_json, updated_at = excluded.updated_at",
        (profile_id, track_id, json.dumps(groups, ensure_ascii=False), clock.now_iso()),
    )
