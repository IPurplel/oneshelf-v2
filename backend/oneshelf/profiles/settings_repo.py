"""Read side of the content filter (CONTRACT FILE). P1 writes the row via profiles/repo.py."""

from __future__ import annotations

import json
from typing import Any

from oneshelf.api.schemas import ContentFilter, HiddenSources
from oneshelf.settings import defaults


def _creator(conn: Any, profile_id: str) -> str | None:
    r = conn.execute("SELECT created_by FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return None if r is None else r["created_by"]


def _own_filter(conn: Any, profile_id: str) -> ContentFilter:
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


def get_content_filter(conn: Any, profile_id: str) -> ContentFilter:
    """What applies to the profile. Someone's own family never gets more than the owner allowed them (4.6)."""
    own = _own_filter(conn, profile_id)
    creator = _creator(conn, profile_id)
    if creator is None:
        return own
    limit = _own_filter(conn, creator)
    both = [r for r in own.mangadex if r in limit.mangadex]
    return ContentFilter(mangadex=both or [defaults.CONTENT_RATINGS[0]])  # nothing in common: the mildest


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
    """Every source this profile must not see: hidden from them, hidden from the person who added them, and the
    owner's imported files for anyone who made their own account, or adds their own family, and for that family (4.6)."""
    row = conn.execute(
        "SELECT created_by, can_add_people, self_created FROM profiles WHERE id = ?", (profile_id,)
    ).fetchone()
    hidden = _own_hidden(conn, profile_id)
    if row is None:
        return hidden
    if row["created_by"] is not None:
        hidden |= _own_hidden(conn, row["created_by"])
    if row["created_by"] is not None or row["can_add_people"] or row["self_created"]:
        hidden |= defaults.OWNER_ONLY_SOURCES
    return hidden


def _own_hidden(conn: Any, profile_id: str) -> frozenset[str]:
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
