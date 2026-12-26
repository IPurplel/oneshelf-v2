"""May this profile see this work / unit? (CONTRACT, docs/plan/phase-5.md 4.4.)

One rule for every phase-5 entry point and list: a work rated outside the profile's content filter, or reachable
only through sources the owner hid for it, does not exist for the profile -> 404 NOT_FOUND, never 403 (ARCHITECTURE
4.5, O-8, P-1, P-9). Lists use ``Visibility.sql`` so such works are hidden, never deleted (loosening the filter or
unhiding the source brings them back). No SQL text lives here: the fragments come from the repos.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oneshelf.core.errors import ApiError
from oneshelf.library import catalog_read, shelf_repo
from oneshelf.library.catalog_read import UnitRow, WorkRow
from oneshelf.profiles import settings_repo
from oneshelf.progress import repo as progress_repo

# 'mangadex' is the only rating scheme: every non-NULL works.content_rating belongs to it (as api/progress.py)
_RATING_SCHEME = "mangadex"


@dataclass(frozen=True)
class Visibility:
    allowed: frozenset[str] | None  # None = no rating filter
    hidden: frozenset[str]  # source ids hidden from the profile (O-8)

    def sql(self, alias: str = "w") -> tuple[str, list[Any]]:
        """A WHERE fragment over ``works {alias}`` and its bound arguments."""
        rating, rating_args = catalog_read.rating_sql(self.allowed, alias)
        visible, visible_args = shelf_repo.hidden_sources_sql(self.hidden, alias)
        return f"({rating} AND {visible})", [*rating_args, *visible_args]

    def allowed_ids(self, conn: Any, work_ids: list[str]) -> set[str]:
        """``allows`` for many works in one statement."""
        sql, args = self.sql("w")
        return shelf_repo.visible_work_ids(conn, work_ids, sql, args)

    def allows(self, conn: Any, work_id: str) -> bool:
        exists, rating = shelf_repo.work_rating(conn, work_id)
        return (
            exists
            and catalog_read.rating_allowed(rating, self.allowed)
            and shelf_repo.work_visible(conn, work_id, self.hidden)
        )


def for_profile(conn: Any, profile_id: str) -> Visibility:
    return Visibility(
        allowed=settings_repo.allowed_ratings(conn, profile_id, _RATING_SCHEME),
        hidden=settings_repo.get_hidden_sources(conn, profile_id),
    )


def require_work(conn: Any, profile_id: str, work_id: str) -> WorkRow:
    """The work, or 404 when it does not exist for this profile."""
    if not for_profile(conn, profile_id).allows(conn, work_id):
        raise ApiError(404, "NOT_FOUND", "work not found")
    work = catalog_read.get_work(conn, work_id)
    if work is None:  # deleted between the two reads
        raise ApiError(404, "NOT_FOUND", "work not found")
    return work


def require_unit(conn: Any, profile_id: str, unit_id: str) -> tuple[UnitRow, str]:
    """(unit, work_id), or 404 when the unit, its work, or the unit's own source is not visible to the profile."""
    unit = catalog_read.get_unit(conn, unit_id)
    source = progress_repo.unit_source(conn, unit_id)
    work_id = progress_repo.unit_work(conn, unit_id)
    vis = for_profile(conn, profile_id)
    if (
        unit is None
        or source is None
        or work_id is None
        or source in vis.hidden
        or not vis.allows(conn, work_id)
    ):
        raise ApiError(404, "NOT_FOUND", "unit not found")
    return unit, work_id


__all__ = ["Visibility", "for_profile", "require_unit", "require_work"]
