"""E20 with a pasted work URL works for any source with `work`, with or without `search` (phase-2 plan 4.3)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow
from tests.integration._catalog_helpers import fake_of

AsProfile = Callable[..., str]


def test_url_paste_works_without_search_capability(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    fake = fake_of(app)
    fake.info = replace(fake.info, capabilities=fake.info.capabilities - {"search"})

    r = client.get("/api/sources/fake/search", params={"q": "https://fake.test/works/fake-manga"})
    assert r.status_code == 200
    body = r.json()
    assert body["resolved_from_url"] is True
    assert [i["source_key"] for i in body["items"]] == ["fake-manga"]

    r = client.get("/api/sources/fake/search", params={"q": "manga"})
    assert r.status_code == 409 and r.json()["code"] == "CAPABILITY_UNAVAILABLE"


def test_url_paste_needs_the_work_capability(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    fake = fake_of(app)
    fake.info = replace(fake.info, capabilities=frozenset({"catalog"}))
    r = client.get("/api/sources/fake/search", params={"q": "https://fake.test/works/fake-manga"})
    assert r.status_code == 409 and r.json()["code"] == "CAPABILITY_UNAVAILABLE"
