"""E44 pure helpers: the groups a track's units carry. Validation of the written list is
``schemas.TrackPreferencesWrite`` (trim, 1-80 chars, dedupe, at most ``TRACK_PREF_MAX_GROUPS``)."""

from __future__ import annotations

from collections.abc import Sequence

from oneshelf.library.catalog_read import UnitRow


def groups_for_track(units: Sequence[UnitRow]) -> list[str]:
    """Distinct group names, most units first, ties by first appearance. Missing units do not count."""
    counts: dict[str, int] = {}
    for u in units:
        if u.missing_since is not None:
            continue
        for g in dict.fromkeys(u.groups):  # a unit counts once per group
            counts[g] = counts.get(g, 0) + 1
    return sorted(counts, key=lambda g: -counts[g])  # sorted() is stable: ties keep first appearance
