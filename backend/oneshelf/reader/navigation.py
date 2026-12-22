"""Previous / next unit of a track (ARCHITECTURE 8.2, INV-24). Source order only; numbers are never compared
numerically, only for equality (duplicate uploads of one chapter: the same number, and the same volume unless one
upload names none). Among duplicate uploads the profile's
preferred groups (E44) come first, then the current unit's group, then the first in source order; a preferred
group that is absent on a chapter never skips or repeats it."""

from __future__ import annotations

from collections.abc import Sequence

from oneshelf.library.catalog_read import UnitRow

_CANDIDATE = ("available", "unknown", "external")


def _candidate(u: UnitRow) -> bool:
    return u.availability in _CANDIDATE and u.missing_since is None


def _same_chapter(a: UnitRow, b: UnitRow) -> bool:
    if a.number is None or a.number != b.number:
        return False
    return a.volume is None or b.volume is None or a.volume == b.volume


def _pick(units: Sequence[UnitRow], order: range, current: UnitRow, preferred: Sequence[str]) -> str | None:
    cur_groups = set(current.groups)
    first: UnitRow | None = None
    run: list[UnitRow] = []
    for i in order:
        u = units[i]
        if not _candidate(u):
            continue
        if _same_chapter(u, current):
            continue  # a duplicate upload of the chapter we are on
        if first is None:
            first = u
            run.append(u)
            continue
        if all(_same_chapter(u, other) for other in run):
            run.append(u)
            continue
        break
    if first is None:
        return None
    if first.number is not None:
        for group in preferred:
            for u in run:
                if group in u.groups:
                    return u.id
        for u in run:
            if cur_groups & set(u.groups):
                return u.id
    return first.id


def neighbours(
    units: Sequence[UnitRow], current_id: str, preferred: Sequence[str] = ()
) -> tuple[str | None, str | None]:
    idx = next((i for i, u in enumerate(units) if u.id == current_id), None)
    if idx is None:
        return None, None
    current = units[idx]
    prev_id = _pick(units, range(idx - 1, -1, -1), current, preferred)
    next_id = _pick(units, range(idx + 1, len(units)), current, preferred)
    return prev_id, next_id
