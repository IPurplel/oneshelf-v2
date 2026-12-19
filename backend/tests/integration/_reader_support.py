"""Shared fixtures for the reader integration tests (import the fixtures you need into the test module)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.library.catalog_read import TrackRow, UnitRow, WorkRow
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader.pdf_types import FakePdfRenderer
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories

IMAGES = Path(__file__).resolve().parents[1] / "fixtures" / "images"


@dataclass
class Seeded:
    work: WorkRow
    track: TrackRow
    units: list[UnitRow]

    def unit(self, key: str) -> UnitRow:
        return next(u for u in self.units if u.source_key == key)


@pytest.fixture
def fake(fake_registry: SourceRegistry) -> FakeAdapter:
    adapter = fake_registry.get("fake")
    assert isinstance(adapter, FakeAdapter)
    return adapter


@pytest.fixture
def pdf_renderer() -> FakePdfRenderer:
    return FakePdfRenderer()


@pytest.fixture
def app_client(config: Config, fake_registry: SourceRegistry, pdf_renderer: FakePdfRenderer):  # type: ignore[no-untyped-def]
    """The app wired with a FakePdfRenderer (the `client` fixture of conftest uses the stub renderer)."""
    app = create_app(config, registry=fake_registry, pdf_renderer=pdf_renderer)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        yield c


@pytest.fixture
def conn(app_client: TestClient, config: Config):  # type: ignore[no-untyped-def]
    from oneshelf.db.connection import connect

    c = connect(config.db_path)
    yield c
    c.close()


@pytest.fixture
def member(conn: Any) -> ProfileRow:
    return factories.make_profile(conn, name="Member")


@pytest.fixture
def signed_in(app_client: TestClient, conn: Any, member: ProfileRow) -> TestClient:
    from oneshelf.api.deps import SESSION_COOKIE

    token = factories.make_session(conn, member.id)
    app_client.cookies.set(SESSION_COOKIE, token)
    return app_client


@pytest.fixture
def seed(conn: Any) -> Callable[..., Seeded]:
    def go(key: str = "fake-manga", language: str = "en") -> Seeded:
        work, track, units = factories.seed_fake(conn, key, language)
        return Seeded(work, track, units)

    return go
