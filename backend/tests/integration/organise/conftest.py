"""Shared fixtures for phase-5 API tests (P5-0 contract; docs/plan/phase-5.md 4.6). Read-only for P5-1...P5-6.

Two member profiles ("Alice", "Bob") organise the same catalogue rows; ``Library`` holds a visible work with three
units (fake source), a work rated outside the default filter, and a work only on a source hidden from Alice.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.library.catalog_read import UnitRow, WorkRow
from oneshelf.profiles import repo as profiles_repo
from oneshelf.profiles.models import ProfileRow
from tests import factories

OP = "op-0000-0000-0001"


def op(n: int) -> str:
    """A distinct, valid client operation id."""
    return f"op-{n:012d}"


@dataclass
class Library:
    work: WorkRow  # visible to both profiles; units u[0..2] on the fake source
    units: list[UnitRow]
    other: WorkRow  # a second visible work (ordering, multi-membership)
    filtered: WorkRow  # rated 'erotica': outside the default content filter
    hidden: WorkRow  # only on source 'hiddensrc', hidden from Alice (O-8)


@pytest.fixture
def alice(conn: Any) -> ProfileRow:
    return factories.make_profile(conn, name="Alice")


@pytest.fixture
def bob(conn: Any) -> ProfileRow:
    return factories.make_profile(conn, name="Bob")


@pytest.fixture
def library(conn: Any, alice: ProfileRow) -> Library:
    work = factories.make_work(conn, title="ون بيس", content_type="manga", content_rating="safe")
    track = factories.make_track(conn, work.id, source_id="fake", cover_url="https://fake.test/c/1.jpg")
    units = factories.make_units(conn, track.id, 3)
    other = factories.make_work(conn, title="Second Work", content_type="book")
    factories.make_units(conn, factories.make_track(conn, other.id).id, 1)
    filtered = factories.make_work(conn, title="Filtered", content_rating="erotica")
    factories.make_track(conn, filtered.id)
    hidden = factories.make_work(conn, title="Hidden Source Work")
    factories.make_units(conn, factories.make_track(conn, hidden.id, source_id="hiddensrc").id, 1)
    profiles_repo.put_settings(conn, alice.id, {"hidden_sources": {"source_ids": ["hiddensrc"]}})
    conn.commit()
    return Library(work=work, units=units, other=other, filtered=filtered, hidden=hidden)


@pytest.fixture
def as_alice(
    client: TestClient, alice: ProfileRow, as_profile: Callable[..., str]
) -> Callable[[], TestClient]:
    def apply() -> TestClient:
        as_profile(client, alice)
        return client

    return apply


@pytest.fixture
def as_bob(client: TestClient, bob: ProfileRow, as_profile: Callable[..., str]) -> Callable[[], TestClient]:
    def apply() -> TestClient:
        as_profile(client, bob)
        return client

    return apply
