"""Release detection against a baseline (P4-3; docs/plan/phase-4.md P4-3). No network, no commit."""

from __future__ import annotations

from typing import Any

from oneshelf.follows import watch_repo
from oneshelf.follows.types import DetectResult
from oneshelf.library import catalog_trust


def detect(conn: Any, track_id: str, *, now_iso: str) -> DetectResult:
    """Run inside the caller's ``with transaction(conn):``. Compares the stored units of ``track_id`` with its
    watch baseline and the catalogue trust state; releases new units as one batch (each unit at most once).

    A unit is new when it was first seen after the baseline; ``release_units`` is the memory, so the baseline does
    not move on release and a unit that disappears and returns is not released again."""
    watch = watch_repo.get(conn, track_id)
    if watch is None:
        return DetectResult(track_id, "none")
    trust = catalog_trust.get_state(conn, track_id)
    if trust.state == "suspicious":
        return DetectResult(track_id, "suspicious")
    if watch.baseline_at is None:
        watch_repo.set_baseline(conn, track_id, now_iso, now=now_iso)
        return DetectResult(track_id, "baseline")
    if trust.rebased_at is not None and trust.rebased_at > watch.baseline_at:
        watch_repo.set_baseline(conn, track_id, now_iso, now=now_iso)
        return DetectResult(track_id, "absorbed")
    candidates = watch_repo.candidate_units(conn, track_id, watch.baseline_at)
    if not candidates:
        return DetectResult(track_id, "none")
    batch = watch_repo.insert_batch(conn, track_id, candidates, detected_at=now_iso)
    if batch is None:
        return DetectResult(track_id, "none")
    return DetectResult(track_id, "new", batch)
