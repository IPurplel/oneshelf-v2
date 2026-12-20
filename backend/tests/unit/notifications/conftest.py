from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows.types import ReleaseBatch
from tests import factories


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "db" / "oneshelf.db"
    migrate(path, tmp_path / "snaps")
    c = connect(path)
    yield c
    c.close()


@dataclass
class Scene:
    work_id: str
    track_id: str
    unit_ids: list[str]


def make_scene(
    db: sqlite3.Connection, *, n: int = 3, rating: str | None = None, source: str = "fake"
) -> Scene:
    w = factories.make_work(db, content_rating=rating)
    t = factories.make_track(db, w.id, source_id=source)
    us = factories.make_units(db, t.id, n)
    return Scene(w.id, t.id, [u.id for u in us])


def set_first_seen(db: sqlite3.Connection, unit_ids: list[str], at: str) -> None:
    for u in unit_ids:
        db.execute("UPDATE units SET first_seen_at = ? WHERE id = ?", (at, u))


def follow(
    db: sqlite3.Connection,
    profile_id: str,
    scene: Scene,
    *,
    at: str,
    notify: bool = True,
    download_new: bool = False,
) -> None:
    follows_repo.upsert(
        db, profile_id, scene.track_id, scene.work_id, notify=notify, download_new=download_new, now=at
    )


def release(db: sqlite3.Connection, scene: Scene, unit_ids: list[str], *, at: str) -> ReleaseBatch:
    batch = watch_repo.insert_batch(db, scene.track_id, unit_ids, detected_at=at)
    assert batch is not None
    return batch
