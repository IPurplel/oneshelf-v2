"""Shared unit-test fixtures: a migrated database (`db`) and three seeded unit ids (`unit_ids`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from tests import factories


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "db" / "oneshelf.db"
    migrate(path, tmp_path / "snaps")
    c = connect(path)
    yield c
    c.close()


@pytest.fixture
def unit_ids(db: sqlite3.Connection) -> list[str]:
    work = factories.make_work(db, title="Seed Work")
    track = factories.make_track(db, work.id)
    return [u.id for u in factories.make_units(db, track.id, 3)]
