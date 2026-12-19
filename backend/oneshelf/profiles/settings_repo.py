"""Read side of the content filter (CONTRACT FILE). P1 writes the row via profiles/repo.py."""

from __future__ import annotations

import json
from typing import Any

from oneshelf.api.schemas import ContentFilter, HiddenSources
from oneshelf.settings import defaults


def get_content_filter(conn: Any, profile_id: str) -> ContentFilter:
    """Stored 'content_filter' or PROFILE_CONTENT_FILTER_DEFAULT."""
    row = conn.execute(
        "SELECT value_json FROM profile_settings WHERE profile_id = ? AND key = 'content_filter'",
        (profile_id,),
    ).fetchone()
    if row is not None:
        try:
            return ContentFilter.model_validate(json.loads(row["value_json"]))
        except ValueError:
            pass  # a corrupt row falls back to the safe default rather than exposing everything
    return ContentFilter.model_validate(defaults.PROFILE_CONTENT_FILTER_DEFAULT)


def allowed_ratings(conn: Any, profile_id: str, rating_scheme: str | None) -> frozenset[str] | None:
    """None scheme (e.g. gutenberg) -> None -> no filtering."""
    if rating_scheme is None:
        return None
    filt = get_content_filter(conn, profile_id)
    allowed = getattr(filt, rating_scheme, None)
    if allowed is None:
        allowed = defaults.PROFILE_CONTENT_FILTER_DEFAULT.get(rating_scheme)
    return None if allowed is None else frozenset(allowed)


def get_hidden_sources(conn: Any, profile_id: str) -> frozenset[str]:
    """Owner decision O-8: source ids the owner hid from this profile (stored `{"source_ids": [...]}`).

    No row or an unreadable row -> nothing hidden (there is no safe default to fall back to; the owner sees
    the list in settings and can set it again). Written by E45 via ``profiles.repo.put_settings``."""
    row = conn.execute(
        "SELECT value_json FROM profile_settings WHERE profile_id = ? AND key = 'hidden_sources'",
        (profile_id,),
    ).fetchone()
    if row is None:
        return frozenset()
    try:
        return frozenset(HiddenSources.model_validate(json.loads(row["value_json"])).source_ids)
    except ValueError:
        return frozenset()
