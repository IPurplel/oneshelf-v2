"""E44 helpers: group listing and the repo (per-profile, upsert, empty deletes)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from oneshelf.api.schemas import TrackPreferencesWrite
from oneshelf.db.connection import transaction
from oneshelf.library import track_prefs, track_prefs_repo
from oneshelf.profiles.models import ProfileRow
from tests import factories
from tests.unit.reader.test_navigation import unit


def test_groups_most_units_first_ties_by_first_appearance() -> None:
    units = [
        unit("1", "1", ("B",)),
        unit("2", "2", ("A",)),
        unit("3", "3", ("A", "C")),
        unit("4", "4", ("D",)),
        unit("5", "5"),
    ]
    assert track_prefs.groups_for_track(units) == ["A", "B", "C", "D"]


def test_groups_empty_when_no_unit_has_a_group() -> None:
    assert track_prefs.groups_for_track([unit("1", "1")]) == []


def test_write_trims_dedupes_and_keeps_order() -> None:
    w = TrackPreferencesWrite(preferred_groups=["  B ", "A", "B"])
    assert w.preferred_groups == ["B", "A"]


@pytest.mark.parametrize("bad", [[""], ["   "], ["x" * 81], [f"g{i}" for i in range(6)]])
def test_write_rejects_empty_long_and_too_many(bad: list[str]) -> None:
    with pytest.raises(ValidationError):
        TrackPreferencesWrite(preferred_groups=bad)


@pytest.fixture
def track_id(conn: Any) -> str:
    _, track, _ = factories.seed_fake(conn, "fake-manga", "en")
    return track.id


def test_repo_default_empty_upsert_and_empty_deletes(conn: Any, member: ProfileRow, track_id: str) -> None:
    assert track_prefs_repo.get(conn, member.id, track_id) == []
    with transaction(conn):
        track_prefs_repo.put(conn, member.id, track_id, ["Group B", "Group A"])
    assert track_prefs_repo.get(conn, member.id, track_id) == ["Group B", "Group A"]
    with transaction(conn):
        track_prefs_repo.put(conn, member.id, track_id, ["Group A"])
    assert track_prefs_repo.get(conn, member.id, track_id) == ["Group A"]
    with transaction(conn):
        track_prefs_repo.put(conn, member.id, track_id, [])
    assert track_prefs_repo.get(conn, member.id, track_id) == []
    n = conn.execute("SELECT count(*) FROM track_preferences WHERE profile_id = ?", (member.id,)).fetchone()[
        0
    ]
    assert n == 0


def test_repo_is_per_profile(conn: Any, member: ProfileRow, track_id: str) -> None:
    other = factories.make_profile(conn, name="Other")
    with transaction(conn):
        track_prefs_repo.put(conn, member.id, track_id, ["Group B"])
    assert track_prefs_repo.get(conn, other.id, track_id) == []
    with transaction(conn):
        track_prefs_repo.put(conn, other.id, track_id, [])  # must not delete the member's row
    assert track_prefs_repo.get(conn, member.id, track_id) == ["Group B"]


def test_repo_unknown_track_reads_empty(conn: Any, member: ProfileRow, track_id: str) -> None:
    with transaction(conn):
        track_prefs_repo.put(conn, member.id, track_id, ["Group B"])
    assert track_prefs_repo.get(conn, member.id, "no-such-track") == []
