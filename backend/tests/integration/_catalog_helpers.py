"""Helpers shared by the P2a integration tests."""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI

from oneshelf.core import clock
from oneshelf.sources.fake import FakeAdapter


def fake_of(app: FastAPI) -> FakeAdapter:
    adapter = app.state.registry.get("fake")
    assert isinstance(adapter, FakeAdapter)
    return adapter


def set_filter(conn: Any, profile_id: str, ratings: list[str]) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (profile_id, "content_filter", json.dumps({"mangadex": ratings}), clock.now_iso()),
    )


def count(conn: Any, table: str) -> int:
    return int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608  (fixed names)
