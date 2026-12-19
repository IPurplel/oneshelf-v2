"""May this profile download this unit? (plan 0.1 and P3-2 item 1).

Only what the requester can already open is downloadable: the content filter and hidden sources of the requesting
profile apply, the reader must classify the unit as ``pages``/``epub``, and the source policy (O-16) must allow it.
WEBTOON and Tapas never are (``DOWNLOADS_NEVER``, not a setting). ``profile_id=None`` is the system (no filter).
"""

from __future__ import annotations

from typing import Any, Literal

from oneshelf.core.caches import Caches
from oneshelf.files import downloads_repo
from oneshelf.files.household_repo import FilesSettings, source_download_allowed
from oneshelf.files.local_index import LocalIndex
from oneshelf.library import catalog_read
from oneshelf.profiles import settings_repo
from oneshelf.reader.service import classify_unit
from oneshelf.sources.base import SourceRegistry

Eligibility = Literal["ok", "already_local", "queued", "not_readable", "source_policy"]


class _NoBooks:
    def get(self, key: str, *, promote: bool = True) -> None:
        return None


class _NoCaches:
    """``classify_unit`` only asks ``caches.books`` whether a book is cached; without caches nothing is."""

    books = _NoBooks()


def check(
    conn: Any,
    registry: SourceRegistry,
    local_index: LocalIndex,
    settings: FilesSettings,
    profile_id: str | None,
    unit_id: str,
    *,
    caches: Caches | None = None,
    ignore_job: str | None = None,
) -> Eligibility:
    """``ignore_job``: the engine re-checks a unit whose own job is already active; that job is not "queued"."""
    unit = catalog_read.get_unit(conn, unit_id)
    track = catalog_read.get_track(conn, unit.track_id) if unit else None
    work = catalog_read.get_work(conn, track.work_id) if track else None
    if unit is None or track is None or work is None:
        return "not_readable"
    if profile_id is not None:
        if track.source_id in settings_repo.get_hidden_sources(conn, profile_id):
            return "not_readable"
        try:
            scheme = registry.info(track.source_id).rating_scheme
        except KeyError:
            return "not_readable"
        allowed = settings_repo.allowed_ratings(conn, profile_id, scheme)
        if not catalog_read.rating_allowed(work.content_rating, allowed):
            return "not_readable"
    if not source_download_allowed(settings, track.source_id):
        return "source_policy"
    if not _registered_and_enabled(registry, track.source_id):
        return "not_readable"
    kind, _ = classify_unit(
        registry,
        caches if caches is not None else _NoCaches(),  # type: ignore[arg-type]
        local_index,
        unit,
        track,
        work,
    )
    if kind not in ("pages", "epub"):
        return "not_readable"
    if local_index.get(unit_id) is not None:
        return "already_local"
    if _active_job_other_than(conn, unit_id, ignore_job):
        return "queued"
    return "ok"


def _registered_and_enabled(registry: SourceRegistry, source_id: str) -> bool:
    try:
        registry.info(source_id)
    except KeyError:
        return False
    return registry.is_enabled(source_id)


def _active_job_other_than(conn: Any, unit_id: str, ignore_job: str | None) -> bool:
    if ignore_job is None:
        return downloads_repo.has_active_download(conn, unit_id)
    return downloads_repo.has_active_download_other_than(conn, unit_id, ignore_job)
