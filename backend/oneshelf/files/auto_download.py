"""Auto-download while reading (O-20, INV-8: off by default).

``notify_progress`` is called by ``progress.service.write`` after the progress transaction committed. It never
blocks and never raises: it hands (profile, unit) to the registered hook (the download engine's ``on_progress``,
which only enqueues work for its own thread). With no hook registered it does nothing. P3-2 implements the engine
side; the wiring (``set_hook``) is already in ``app.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from oneshelf.core.caches import Caches
from oneshelf.files import downloads_repo, eligibility
from oneshelf.files.household_repo import FilesSettings
from oneshelf.files.local_index import LocalIndex
from oneshelf.library import catalog_read, track_prefs_repo
from oneshelf.reader.navigation import neighbours
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry

log = logging.getLogger("oneshelf.files.auto_download")

_hook: Callable[[str, str], None] | None = None


def set_hook(hook: Callable[[str, str], None] | None) -> None:
    global _hook
    _hook = hook


def notify_progress(profile_id: str, unit_id: str) -> None:
    hook = _hook
    if hook is None:
        return
    try:
        hook(profile_id, unit_id)
    except Exception:  # noqa: BLE001  (a progress write must never fail because of a download hint)
        log.warning("auto-download hook failed", exc_info=True)


_MAX_WALK = 200  # units examined past the one being read: a track of skipped units never loops forever


def plan_next(
    conn: Any,
    registry: SourceRegistry,
    local_index: LocalIndex,
    settings: FilesSettings,
    caches: Caches | None,
    profile_id: str,
    unit_id: str,
) -> list[str]:
    """The units to queue for ``profile_id`` who just wrote progress on ``unit_id`` (O-20).

    Walks forward in track order (INV-24, the reader's own ``navigation``): a unit the profile may download is
    queued; one that is already local or already queued counts as covered; one the profile cannot open is skipped
    without counting; a source the household turned off ends the walk. Off (INV-8) unless the profile asked."""
    n = min(downloads_repo.auto_download_next(conn, profile_id), defaults.AUTO_DOWNLOAD_MAX_NEXT)
    if n <= 0:
        return []
    unit = catalog_read.get_unit(conn, unit_id)
    if unit is None:
        return []
    units = catalog_read.list_units(conn, unit.track_id)
    preferred = track_prefs_repo.get(conn, profile_id, unit.track_id)
    out: list[str] = []
    covered, current = 0, unit_id
    for _ in range(_MAX_WALK):
        if covered >= n:
            break
        _, nxt = neighbours(units, current, preferred)
        if nxt is None:
            break
        current = nxt
        verdict = eligibility.check(conn, registry, local_index, settings, profile_id, nxt, caches=caches)
        if verdict == "ok":
            out.append(nxt)
            covered += 1
        elif verdict in ("already_local", "queued"):
            covered += 1
        elif verdict == "source_policy":
            break
    return out
