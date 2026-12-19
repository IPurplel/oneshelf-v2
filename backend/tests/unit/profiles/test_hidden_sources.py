"""O-8 contract: stored profile setting `hidden_sources` (read side in settings_repo)."""

from __future__ import annotations

import json
from typing import Any

from oneshelf.core import clock
from oneshelf.profiles import settings_repo
from tests import factories


def _put(conn: Any, profile_id: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (profile_id, "hidden_sources", value, clock.now_iso()),
    )


def test_default_is_empty(conn: Any) -> None:
    p = factories.make_profile(conn, name="A")
    assert settings_repo.get_hidden_sources(conn, p.id) == frozenset()


def test_reads_the_stored_list_per_profile(conn: Any) -> None:
    a = factories.make_profile(conn, name="A")
    b = factories.make_profile(conn, name="B")
    _put(conn, a.id, json.dumps({"source_ids": ["webtoon", "tapas"]}))
    assert settings_repo.get_hidden_sources(conn, a.id) == {"webtoon", "tapas"}
    assert settings_repo.get_hidden_sources(conn, b.id) == frozenset()


def test_corrupt_row_hides_nothing_new(conn: Any) -> None:
    a = factories.make_profile(conn, name="A")
    _put(conn, a.id, "[1, 2]")
    assert settings_repo.get_hidden_sources(conn, a.id) == frozenset()
    _put(conn, a.id, json.dumps({"source_ids": [3]}))
    assert settings_repo.get_hidden_sources(conn, a.id) == frozenset()
