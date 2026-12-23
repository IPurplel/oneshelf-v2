"""Profile setting discover_sources: null = every visible source with `latest`, [] = none, else an ordered list."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.profiles import repo
from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.base import SourceRegistry
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories

URL = "/api/me/settings"


@pytest.fixture
def fake_registry() -> SourceRegistry:
    """`fake` has `latest`; `local` does not; `tapas` has it too."""
    no_latest, other = FakeAdapter(), FakeAdapter()
    no_latest.info = replace(
        no_latest.info, id="local", capabilities=no_latest.info.capabilities - {"latest"}
    )
    other.info = replace(other.info, id="tapas")
    no_latest.host_classes = other.host_classes = ()  # real ids need no fake budgets (check_caps)
    return SimpleRegistry([FakeAdapter(), no_latest, other])


@pytest.fixture
def me(client: TestClient, member: ProfileRow, as_profile: Callable[..., str]) -> TestClient:
    as_profile(client, member)
    return client


def test_default_is_null(me: TestClient) -> None:
    assert me.get(URL).json()["discover_sources"] is None


def test_set_list_keeps_order_and_persists(me: TestClient) -> None:
    r = me.patch(URL, json={"discover_sources": ["tapas", "fake"]})
    assert r.status_code == 200 and r.json()["discover_sources"] == ["tapas", "fake"]
    assert me.get(URL).json()["discover_sources"] == ["tapas", "fake"]


def test_empty_list_means_none(me: TestClient) -> None:
    assert me.patch(URL, json={"discover_sources": []}).json()["discover_sources"] == []
    assert me.get(URL).json()["discover_sources"] == []


def test_null_resets_to_default(me: TestClient) -> None:
    me.patch(URL, json={"discover_sources": ["fake"]})
    r = me.patch(URL, json={"discover_sources": None})
    assert r.status_code == 200 and r.json()["discover_sources"] is None
    assert me.get(URL).json()["discover_sources"] is None


def test_patching_other_keys_keeps_discover_sources(me: TestClient) -> None:
    me.patch(URL, json={"discover_sources": ["fake"]})
    me.patch(URL, json={"auto_download": {"next_units": 1}})
    assert me.get(URL).json()["discover_sources"] == ["fake"]


@pytest.mark.parametrize("bad", [["nope"], ["local"], ["fake", "fake"], ["fake", "local"], "fake", [1]])
def test_invalid_values_are_422_and_change_nothing(me: TestClient, bad: Any) -> None:
    me.patch(URL, json={"discover_sources": ["tapas"]})
    r = me.patch(URL, json={"discover_sources": bad})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
    assert me.get(URL).json()["discover_sources"] == ["tapas"]


def test_hidden_source_is_422(me: TestClient, conn: Any, member: ProfileRow) -> None:
    with conn:
        repo.put_settings(conn, member.id, {"hidden_sources": {"source_ids": ["fake"]}})
    assert me.patch(URL, json={"discover_sources": ["fake"]}).status_code == 422
    assert me.patch(URL, json={"discover_sources": ["tapas"]}).status_code == 200


def test_one_profile_does_not_change_another(
    client: TestClient, conn: Any, as_profile: Callable[..., str]
) -> None:
    a, b = factories.make_profile(conn, name="A"), factories.make_profile(conn, name="B")
    as_profile(client, a)
    assert client.patch(URL, json={"discover_sources": ["fake"]}).status_code == 200
    as_profile(client, b)
    assert client.get(URL).json()["discover_sources"] is None
    client.patch(URL, json={"discover_sources": []})
    as_profile(client, a)
    assert client.get(URL).json()["discover_sources"] == ["fake"]


def test_get_leaves_out_a_source_hidden_after_it_was_chosen(
    me: TestClient, conn: Any, member: ProfileRow
) -> None:
    assert me.patch(URL, json={"discover_sources": ["fake", "tapas"]}).status_code == 200
    with conn:
        repo.put_settings(conn, member.id, {"hidden_sources": {"source_ids": ["fake"]}})
    assert me.get(URL).json()["discover_sources"] == ["tapas"]
    # and the profile can save again without the hidden id blocking it
    assert me.patch(URL, json={"discover_sources": ["tapas"]}).status_code == 200


def test_the_list_may_name_every_source() -> None:
    from oneshelf.api.schemas import ProfileSettingsPatch, SmartQuery

    ids = [f"site-{i}" for i in range(120)]
    assert ProfileSettingsPatch(discover_sources=ids).discover_sources == ids
    assert SmartQuery(sources=ids).sources == ids
