"""INV-1 "suspicious catalogue" (phase 4): the trust state of a track's stored chapter list.

Table ``catalog_trust`` is owned by ``library`` and written only here (ARCHITECTURE 3, one writer per table).
P4-0 implemented the read side (``get_state``); P4-1 implements ``assess`` / ``record`` and calls them from
``catalog_write.apply_catalog`` (docs/plan/phase-4.md §4.2, P4-1). Functions run inside the caller's
transaction and never commit.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from oneshelf.core import clock
from oneshelf.settings import defaults
from oneshelf.sources.base import CatalogResult

TrustName = Literal["trusted", "suspicious"]
SuspicionReason = Literal["collapse", "disjoint"]
Verdict = Literal["trusted", "hold", "confirm"]


@dataclass(frozen=True)
class TrustState:
    track_id: str
    state: TrustName
    reason: SuspicionReason | None
    lost_count: int
    known_count: int
    suspicious_since: str | None
    rebased_at: str | None  # a held change was confirmed by a second agreeing check at this time

    @classmethod
    def trusted(cls, track_id: str) -> TrustState:
        return cls(track_id, "trusted", None, 0, 0, None, None)


@dataclass(frozen=True)
class Assessment:
    """``trusted``: apply as phase 1 did. ``hold``: suspicious; apply without marking anything missing and without
    renumbering known units (INV-1). ``confirm``: a second agreeing complete check; apply normally and rebase."""

    verdict: Verdict
    reason: SuspicionReason | None = None
    lost: frozenset[str] = frozenset()
    known_count: int = 0
    final: bool = False  # a complete, non-partial listing: the only kind that may clear a collapse hold


_STATE = (
    "SELECT track_id, state, reason, lost_count, known_count, suspicious_since, rebased_at FROM catalog_trust"
)


def _state(row: Any) -> TrustState:
    return TrustState(
        track_id=row["track_id"],
        state=row["state"],
        reason=row["reason"],
        lost_count=int(row["lost_count"]),
        known_count=int(row["known_count"]),
        suspicious_since=row["suspicious_since"],
        rebased_at=row["rebased_at"],
    )


def get_state(conn: Any, track_id: str) -> TrustState:
    row = conn.execute(f"{_STATE} WHERE track_id = ?", (track_id,)).fetchone()  # noqa: S608
    return TrustState.trusted(track_id) if row is None else _state(row)


def get_states(conn: Any, track_ids: Sequence[str]) -> dict[str, TrustState]:
    """Only tracks with a stored state; any other is trusted."""
    marks = ",".join("?" for _ in track_ids)
    rows = conn.execute(f"{_STATE} WHERE track_id IN ({marks})", tuple(track_ids))  # noqa: S608
    return {r["track_id"]: _state(r) for r in rows}


def _lost_hash(lost: frozenset[str]) -> str:
    return hashlib.sha256("\n".join(sorted(lost)).encode()).hexdigest()


def _known_keys(conn: Any, track_id: str) -> set[str]:
    """Units listed and reconciled. A provisional order (< 0) is a unit a progressive page just inserted in the
    same refresh, not yet part of the stored list, so it must not mask a disjoint or collapsing result."""
    rows = conn.execute(
        "SELECT source_key FROM units WHERE track_id = ? AND missing_since IS NULL AND source_order >= 0",
        (track_id,),
    ).fetchall()
    return {r["source_key"] for r in rows}


def assess(conn: Any, track_id: str, result: CatalogResult, *, fetched_at: str) -> Assessment:
    """Compare ``result`` with the units stored as listed and the pending suspicion (docs/plan/phase-4.md P4-1,
    O-25). Reads only."""
    known = _known_keys(conn, track_id)
    present = {m.source_key for m in result.units}
    if result.stopped_early:
        if len(known) >= defaults.CATALOG_SUSPICIOUS_MIN_LOST and not (present & known):
            return Assessment("hold", "disjoint", frozenset(), len(known))
        return Assessment("trusted", known_count=len(known))
    lost = frozenset(known - present)
    if (
        len(lost) >= defaults.CATALOG_SUSPICIOUS_MIN_LOST
        and len(lost) / len(known) >= defaults.CATALOG_SUSPICIOUS_MIN_FRACTION
    ):
        row = conn.execute(
            "SELECT state, lost_hash, suspicious_since FROM catalog_trust WHERE track_id = ?", (track_id,)
        ).fetchone()
        if (
            row is not None
            and row["state"] == "suspicious"
            and row["lost_hash"] == _lost_hash(lost)
            and row["suspicious_since"] is not None
            and (clock.from_iso(fetched_at) - clock.from_iso(row["suspicious_since"])).total_seconds()
            >= defaults.CATALOG_SUSPICIOUS_CONFIRM_MIN_S
        ):
            return Assessment("confirm", "collapse", lost, len(known))
        return Assessment("hold", "collapse", lost, len(known))
    return Assessment("trusted", known_count=len(known), final=result.complete)


def record(conn: Any, track_id: str, assessment: Assessment, *, fetched_at: str) -> None:
    """Persist the outcome of ``assess``; writes only when something changes (HDD, one fsync per commit)."""
    row = conn.execute(
        "SELECT state, reason, lost_hash, lost_count, known_count, suspicious_since FROM catalog_trust"
        " WHERE track_id = ?",
        (track_id,),
    ).fetchone()
    now = clock.now_iso()
    if assessment.verdict == "hold":
        if (
            assessment.reason == "disjoint"
            and row is not None
            and row["state"] == "suspicious"
            and (row["reason"] == "collapse")
        ):
            return  # a pending collapse hold is not downgraded by a partial page
        h = _lost_hash(assessment.lost)
        same = row is not None and row["state"] == "suspicious" and row["lost_hash"] == h
        since = row["suspicious_since"] if same else fetched_at
        conn.execute(
            "INSERT INTO catalog_trust(track_id,state,reason,lost_hash,lost_count,known_count,suspicious_since,"
            "last_suspicious_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(track_id) DO UPDATE SET state=excluded.state, reason=excluded.reason,"
            " lost_hash=excluded.lost_hash, lost_count=excluded.lost_count, known_count=excluded.known_count,"
            " suspicious_since=excluded.suspicious_since, last_suspicious_at=excluded.last_suspicious_at,"
            " rebased_at=NULL, updated_at=excluded.updated_at",
            (
                track_id,
                "suspicious",
                assessment.reason,
                h,
                len(assessment.lost),
                assessment.known_count,
                since,
                fetched_at,
                now,
            ),
        )
    elif assessment.verdict == "confirm":
        conn.execute(
            "INSERT INTO catalog_trust(track_id,state,rebased_at,updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(track_id) DO UPDATE SET state='trusted', reason=NULL, lost_hash=NULL, lost_count=0,"
            " known_count=0, suspicious_since=NULL, last_suspicious_at=NULL, rebased_at=excluded.rebased_at,"
            " updated_at=excluded.updated_at",
            (track_id, "trusted", fetched_at, now),
        )
    elif (
        row is not None and row["state"] == "suspicious" and (assessment.final or row["reason"] != "collapse")
    ):
        # recovery. A collapse hold is cleared only by a complete listing: a partial page that happens to share
        # one key with the stored list says nothing about the units the hold is protecting.
        conn.execute(
            "UPDATE catalog_trust SET state='trusted', reason=NULL, lost_hash=NULL, lost_count=0,"
            " known_count=0, suspicious_since=NULL, last_suspicious_at=NULL, updated_at=? WHERE track_id=?",
            (now, track_id),
        )
