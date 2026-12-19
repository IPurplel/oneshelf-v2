"""Shared fixtures (CONTRACT FILE). No dependency on P1+ routes: sessions are created directly in the database."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.api.deps import SESSION_COOKIE
from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lower the scrypt cost for tests only (never in app code)."""
    monkeypatch.setattr(defaults, "PIN_SCRYPT_LOG2_N", 4)


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return Config(data_dir=tmp_path / "data", ram_cache_bytes=64 * 2**20)


@pytest.fixture
def fake_registry() -> SourceRegistry:
    return SimpleRegistry([FakeAdapter()])


@pytest.fixture
def app(config: Config, fake_registry: SourceRegistry) -> FastAPI:
    return create_app(config, registry=fake_registry)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        yield c


@pytest.fixture
def conn(client: TestClient, config: Config) -> Iterator[Any]:
    """A connection to the (migrated) test database; depends on `client` so the app has started."""
    c = connect(config.db_path)
    yield c
    c.close()


@pytest.fixture
def owner_pin() -> str:
    return factories.random_pin()


@pytest.fixture
def owner(conn: Any, owner_pin: str) -> ProfileRow:
    return factories.make_profile(conn, name="Owner", is_owner=True, pin=owner_pin)


@pytest.fixture
def member(conn: Any) -> ProfileRow:
    return factories.make_profile(conn, name="Member")


@pytest.fixture
def as_profile(conn: Any) -> Callable[..., str]:
    """as_profile(client, profile, pin_verified_at=None) -> token. Creates a session row and sets the cookie.
    An owner session without pin_verified_at is locked (PIN_REQUIRED)."""

    def apply(client: TestClient, profile: ProfileRow, *, pin_verified_at: str | None = None) -> str:
        token = factories.make_session(conn, profile.id, pin_verified_at=pin_verified_at)
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE, token)
        return token

    return apply


@pytest.fixture
def as_owner(conn: Any, owner: ProfileRow, as_profile: Callable[..., str]) -> Callable[[TestClient], str]:
    """as_owner(client) -> token: an owner session whose PIN was just verified."""

    def apply(client: TestClient) -> str:
        return as_profile(client, owner, pin_verified_at=clock.now_iso())

    return apply
