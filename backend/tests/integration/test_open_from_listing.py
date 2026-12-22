"""E22 from a listing: a work found by search opens without waiting for the source's work page, which is read
afterwards (ARCHITECTURE 8.4b)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceError
from tests.integration._catalog_helpers import count, fake_of

AsProfile = Callable[..., str]
MANGA = {"source_id": "fake", "source_key": "fake-manga", "language": "ar"}


class Page:
    """The source's work page, held shut until the test opens it."""

    def __init__(self, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        self.open = threading.Event()
        self.reads = 0
        self.fail = False
        self.extra: dict[str, Any] = {"description": "From the work page", "reading_direction": "ltr"}
        real = fake_of(app).get_work

        def get_work(key: str) -> Any:
            self.reads += 1
            assert self.open.wait(10)
            if self.fail:
                raise SourceError("unavailable", "down")
            return replace(real(key), **self.extra)

        monkeypatch.setattr(fake_of(app), "get_work", get_work)


@pytest.fixture
def page(
    client: TestClient,
    app: FastAPI,
    member: ProfileRow,
    as_profile: AsProfile,
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    as_profile(client, member)
    p = Page(app, monkeypatch)
    yield p
    p.open.set()


def search(client: TestClient, q: str = "fake") -> None:
    assert client.get("/api/sources/fake/search", params={"q": q}).json()["items"]


def settled(client: TestClient, work_id: str) -> dict[str, Any]:
    end = time.monotonic() + 5
    while time.monotonic() < end:
        body: dict[str, Any] = client.get(f"/api/works/{work_id}").json()
        if not body["details_pending"]:
            return body
        time.sleep(0.01)
    raise AssertionError("details stayed pending")


def test_opens_from_the_listing_and_fills_in_afterwards(client: TestClient, page: Page) -> None:
    search(client)
    r = client.post("/api/works/resolve", json=MANGA)  # would hang if it waited for the page
    assert r.status_code == 201 and r.json()["created"]
    work = client.get(f"/api/works/{r.json()['work_id']}").json()
    assert work["title"] == "Fake Manga" and work["details_pending"] is True
    units = client.get(f"/api/tracks/{r.json()['track_id']}/units").json()
    assert units["units"], "the chapters do not wait for the page either"
    page.open.set()
    work = settled(client, r.json()["work_id"])
    assert work["description"] == "From the work page" and page.reads == 1
    again = client.post("/api/works/resolve", json=MANGA)
    assert again.json()["work_id"] == r.json()["work_id"] and not again.json()["created"]


@pytest.mark.parametrize("language", ["ar", "fr"])
def test_without_a_usable_listing_the_page_is_read_first(
    client: TestClient, page: Page, language: str
) -> None:
    if language == "fr":  # the listing does not know this language
        search(client)
    page.open.set()
    r = client.post("/api/works/resolve", json={**MANGA, "language": language})
    assert page.reads == 1 and (r.status_code == 201) == (language == "ar")


def test_a_failed_page_leaves_the_work_usable_and_is_tried_again_later(
    client: TestClient, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    search(client)
    page.fail = True
    page.open.set()
    work_id = client.post("/api/works/resolve", json=MANGA).json()["work_id"]
    assert settled(client, work_id)["title"] == "Fake Manga"
    settled(client, work_id)
    assert page.reads == 1  # not on every visit
    page.fail = False
    monkeypatch.setattr(defaults, "ENRICH_RETRY_S", 0)
    assert client.get(f"/api/works/{work_id}").json()["details_pending"] is True
    monkeypatch.undo  # noqa: B018
    assert settled(client, work_id)["description"] == "From the work page" and page.reads == 2


def test_a_page_with_a_blocked_rating_hides_the_work(
    client: TestClient, page: Page, conn: Any, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The listing's rating is only the first word: what the page says is what the filter applies from then on."""
    if fake_of(app).info.rating_scheme is None:
        pytest.skip("the fake source has no rating scheme")
    search(client)
    page.extra = {"content_rating": "pornographic"}
    work_id = client.post("/api/works/resolve", json=MANGA).json()["work_id"]
    page.open.set()
    end = time.monotonic() + 5
    while client.get(f"/api/works/{work_id}").status_code != 404:
        assert time.monotonic() < end
        time.sleep(0.01)


def test_a_hidden_listing_cannot_be_opened(client: TestClient, page: Page, conn: Any) -> None:
    client.get("/api/sources/fake/search", params={"q": "ecchi"})
    page.open.set()
    r = client.post(
        "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-ecchi", "language": "en"}
    )
    assert r.status_code == 404 and count(conn, "works") == 0
