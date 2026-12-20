"""reader.service.classify_unit: the network-free classification the download eligibility check shares (plan 4.6)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from oneshelf.config import Config
from oneshelf.core.caches import Caches, build_caches
from oneshelf.files.local_index import LocalIndex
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


def _classify(registry: SourceRegistry, caches: Caches, rows: tuple) -> tuple:  # type: ignore[type-arg]
    work, track, unit = rows
    return classify_unit(registry, caches, LocalIndex(), unit, track, work)


def _first(db: sqlite3.Connection, key: str, availability: str | None = None) -> tuple:  # type: ignore[type-arg]
    work, track, units = factories.seed_fake(db, key)
    unit = next(u for u in units if availability is None or u.availability == availability)
    return work, track, unit


def test_a_page_source_unit_is_pages_of_images(
    db: sqlite3.Connection, registry: SourceRegistry, caches: Caches
) -> None:
    assert _classify(registry, caches, _first(db, "fake-manga", "available")) == ("pages", "images")


def test_external_and_unavailable_units(
    db: sqlite3.Connection, registry: SourceRegistry, caches: Caches
) -> None:
    work, track, units = factories.seed_fake(db, "fake-manga")
    ext = next((u for u in units if u.availability == "external"), None)
    assert ext is not None, "the fake work has an external chapter"
    assert _classify(registry, caches, (work, track, ext)) == ("external", None)
    work2, track2, units2 = factories.seed_fake(db, "fake-book")
    from dataclasses import replace

    gone = replace(units2[0], availability="unavailable")
    assert _classify(registry, caches, (work2, track2, gone)) == ("unavailable", None)


def test_a_book_is_an_epub_without_asking_the_source_for_its_format(
    db: sqlite3.Connection, registry: SourceRegistry, caches: Caches
) -> None:
    adapter = registry.get("fake")
    before = list(adapter.calls)  # type: ignore[attr-defined]
    assert _classify(registry, caches, _first(db, "fake-book")) == ("epub", None)
    assert _classify(registry, caches, _first(db, "fake-pdf")) == (
        "epub",
        None,
    )  # format resolved at job time
    assert list(adapter.calls) == before  # type: ignore[attr-defined]  # no adapter call: network-free


def test_a_cached_pdf_is_known_to_be_a_pdf(
    db: sqlite3.Connection, registry: SourceRegistry, caches: Caches
) -> None:
    rows = _first(db, "fake-pdf")
    pdf = b"%PDF-1.4\n" + b"0" * 64
    caches.books.put_bytes(f"book:{rows[2].id}", pdf, "application/pdf")
    assert _classify(registry, caches, rows) == ("pages", "pdf")


def test_an_unknown_source_is_unavailable(db: sqlite3.Connection, caches: Caches) -> None:
    rows = _first(db, "fake-manga", "available")
    assert _classify(SimpleRegistry([]), caches, rows) == ("unavailable", None)
