"""Catalogue writes (stub; P2a implements - docs/plan/phase-1.md 4.3). Only this module writes works/tracks/units/covers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from oneshelf.library.catalog_read import TrackRow, WorkRow
from oneshelf.sources.base import CatalogResult, UnitMeta, WorkMeta


def find_track(conn: Any, source_id: str, source_key: str, language: str) -> TrackRow | None:
    raise NotImplementedError("owned by P2a")


def find_work_for_source_key(conn: Any, source_id: str, source_key: str) -> str | None:
    raise NotImplementedError("owned by P2a")


def insert_work(conn: Any, meta: WorkMeta) -> WorkRow:
    raise NotImplementedError("owned by P2a")


def update_work_from_meta(conn: Any, work_id: str, meta: WorkMeta) -> None:
    raise NotImplementedError("owned by P2a")


def insert_track(conn: Any, work_id: str, source_id: str, meta: WorkMeta, language: str) -> TrackRow:
    raise NotImplementedError("owned by P2a")


def apply_catalog(conn: Any, track_id: str, result: CatalogResult, *, fetched_at: str) -> Any:
    raise NotImplementedError("owned by P2a")


def upsert_batch(
    conn: Any,
    track_id: str,
    batch: Sequence[UnitMeta],
    *,
    first_position: int,
    newest_first: bool,
    seen_at: str,
) -> int:
    raise NotImplementedError("owned by P2a")


def register_cover(conn: Any, source_id: str, url: str) -> str:
    raise NotImplementedError("owned by P2a")


def get_cover(conn: Any, cover_id: str) -> Any | None:
    raise NotImplementedError("owned by P2a")


def touch_cover(conn: Any, cover_id: str, *, fetched: Any) -> None:
    raise NotImplementedError("owned by P2a")
