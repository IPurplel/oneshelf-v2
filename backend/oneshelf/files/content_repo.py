"""SQL for ``local_files`` (plan 3: P3-0 owns ``list_local_files``; P3-1 adds the rest). Parameterized only."""

from __future__ import annotations

from typing import Any

from oneshelf.files.types import LazyNames, LocalFile

_COLUMNS = "unit_id, rel_path, format, size_bytes, sha256, page_count, meta_json, origin, created_at"


def row_to_local_file(row: Any) -> LocalFile:
    return LocalFile(
        unit_id=row["unit_id"],
        rel_path=row["rel_path"],
        format=row["format"],
        size_bytes=row["size_bytes"],
        sha256=row["sha256"],
        page_names=LazyNames(row["meta_json"]),
        page_count=row["page_count"],
        origin=row["origin"],
        created_at=row["created_at"],
    )


def list_local_files(conn: Any) -> list[LocalFile]:
    """Every row, one SELECT: the whole ``LocalIndex`` is built from this at startup."""
    return [row_to_local_file(r) for r in conn.execute(f"SELECT {_COLUMNS} FROM local_files")]  # noqa: S608
