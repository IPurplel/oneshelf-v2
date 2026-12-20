"""Phase 4 (0005_follows): table classification for the scoping lint (ARCHITECTURE 5.4)."""

from __future__ import annotations

import re
from pathlib import Path

from tests.unit.test_profile_scoping import PER_PROFILE

MIGRATION = Path(__file__).resolve().parents[2] / "oneshelf" / "db" / "migrations" / "0005_follows.sql"
PER_PROFILE_TABLES = {"follows", "notifications"}
SHARED_TABLES = {"track_watch", "release_batches", "release_units", "catalog_trust"}


def _tables() -> dict[str, str]:
    text = MIGRATION.read_text()
    return {
        m.group(1): m.group(2) for m in re.finditer(r"CREATE TABLE (\w+)\s*\((.*?)\n\)", text, re.S | re.I)
    }


def test_every_phase4_table_is_classified() -> None:
    assert set(_tables()) == PER_PROFILE_TABLES | SHARED_TABLES


def test_per_profile_tables_lead_with_profile_id_and_are_linted() -> None:
    tables = _tables()
    for t in PER_PROFILE_TABLES:
        assert re.search(
            r"profile_id\s+TEXT NOT NULL REFERENCES profiles\(id\) ON DELETE CASCADE", tables[t]
        ), t
        assert re.search(r"PRIMARY KEY \(profile_id,", tables[t]), t
        assert PER_PROFILE.search(t), f"add {t} to PER_PROFILE in test_profile_scoping.py"


def test_shared_tables_have_no_profile_column() -> None:
    tables = _tables()
    for t in SHARED_TABLES:
        assert not re.search(r"\bprofile_id\b", tables[t]), t
