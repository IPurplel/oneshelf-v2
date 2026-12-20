"""Release detection against a baseline (P4-3; docs/plan/phase-4.md P4-3). No network, no commit."""

from __future__ import annotations

from typing import Any

from oneshelf.follows.types import DetectResult


def detect(conn: Any, track_id: str, *, now_iso: str) -> DetectResult:
    """Run inside the caller's ``with transaction(conn):``. Compares the stored units of ``track_id`` with its
    watch baseline and the catalogue trust state; releases new units as one batch (each unit at most once)."""
    raise NotImplementedError("P4-3")
