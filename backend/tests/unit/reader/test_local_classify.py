"""classify_unit's local-first branch (INV-11, plan P3-3 item 1/6)."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.core.caches import Caches, build_caches
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import LocalFile
from oneshelf.reader.local import local_state, local_unit_count
from oneshelf.reader.service import classify_unit
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories


@pytest.fixture
def caches(tmp_path: Path) -> Caches:
    return build_caches(Config(data_dir=tmp_path, ram_cache_bytes=8 * 2**20))


@pytest.fixture
def registry() -> SourceRegistry:
    return SimpleRegistry([FakeAdapter()])


def entry(unit_id: str, fmt: str) -> LocalFile:
    return LocalFile(
        unit_id,
        f"library/{unit_id}.{fmt}",
        fmt,
        10,
        "ab" * 32,
        ("0001.jpg",) if fmt == "cbz" else (),
        1,
        "download",
        "t",  # type: ignore[arg-type]
    )


def rows(db: sqlite3.Connection, key: str, availability: str | None = None) -> tuple:  # type: ignore[type-arg]
    work, track, units = factories.seed_fake(db, key)
    unit = next(u for u in units if availability is None or u.availability == availability)
    return work, track, unit


@pytest.mark.parametrize(
    ("work_key", "fmt", "expected"),
    [
        ("fake-manga", "cbz", ("pages", "images")),
        ("fake-book", "epub", ("epub", None)),
        ("fake-book", "pdf", ("pages", "pdf")),
        ("fake-manga", "epub", ("epub", None)),  # the file decides, not the work type
    ],
)
def test_each_local_format_classifies_from_the_file(
    db: sqlite3.Connection,
    registry: SourceRegistry,
    caches: Caches,
    work_key: str,
    fmt: str,
    expected: tuple,  # type: ignore[type-arg]
) -> None:
    work, track, unit = rows(db, work_key, "available" if work_key == "fake-manga" else None)
    idx = LocalIndex()
    idx.put(entry(unit.id, fmt))
    assert classify_unit(registry, caches, idx, unit, track, work) == expected


def test_a_local_unit_opens_though_the_source_marks_it_external_or_is_gone(
    db: sqlite3.Connection, caches: Caches, registry: SourceRegistry
) -> None:
    work, track, units = factories.seed_fake(db, "fake-manga")
    ext = next(u for u in units if u.availability == "external")
    idx = LocalIndex()
    idx.put(entry(ext.id, "cbz"))
    assert classify_unit(registry, caches, idx, ext, track, work) == ("pages", "images")
    gone = replace(ext, availability="unavailable")
    assert classify_unit(registry, caches, idx, gone, track, work) == ("pages", "images")
    assert classify_unit(SimpleRegistry([]), caches, idx, ext, track, work) == ("pages", "images")


def test_unusable_root_falls_back_to_the_source_path(
    db: sqlite3.Connection, caches: Caches, registry: SourceRegistry
) -> None:
    work, track, unit = rows(db, "fake-manga", "available")
    idx = LocalIndex()
    idx.put(entry(unit.id, "epub"))
    idx.set_root_state("unavailable")
    assert classify_unit(registry, caches, idx, unit, track, work) == ("pages", "images")


def test_local_state_and_track_count(db: sqlite3.Connection) -> None:
    idx = LocalIndex()
    idx.put(entry("a", "cbz"))
    assert local_state(idx, "a") == "ready"
    assert local_state(idx, "b") == "none"
    assert local_unit_count(idx, ["a", "b"]) == 1
    idx.set_root_state("unavailable")
    assert local_state(idx, "a") == "unavailable"
    assert local_unit_count(idx, ["a", "b"]) == 0
