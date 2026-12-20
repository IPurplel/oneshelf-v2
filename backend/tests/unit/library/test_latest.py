"""LatestService / cover ranking (phase-1 LATER 9): covers beyond the first six of a results page are PREFETCH."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.library import catalog_read
from oneshelf.library.catalog import get_catalog_service
from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.base import Priority, SearchResult, Ticket
from oneshelf.sources.fake import FakeAdapter
from tests import factories


def _eight(fake: FakeAdapter) -> Callable[..., SearchResult]:
    base = fake.search("fake", 1, languages=[]).items[0]
    items = tuple(
        replace(base, source_key=f"k{i}", cover_url=f"https://fake.test/covers/k{i}.png") for i in range(8)
    )

    def latest(page: int, *, ticket: Ticket | None = None) -> SearchResult:
        return SearchResult(items, None)

    return latest


def _fetches(fake: FakeAdapter) -> dict[str, Priority]:
    return {key: prio for method, key, _, prio in fake.calls if method == "fetch_cover"}


@pytest.mark.parametrize("via", ["latest", "search"])
def test_only_the_first_six_covers_of_a_page_are_interactive(
    client: TestClient,
    app: FastAPI,
    member: ProfileRow,
    as_profile: Callable[..., str],
    monkeypatch: pytest.MonkeyPatch,
    via: str,
) -> None:
    fake = app.state.registry.get("fake")
    maker = _eight(fake)
    if via == "latest":
        monkeypatch.setattr(fake, "latest", maker)
        url, params = "/api/sources/fake/latest", {}
    else:
        monkeypatch.setattr(fake, "search", lambda q, page, *, languages, content_ratings=None: maker(page))
        url, params = "/api/sources/fake/search", {"q": "anything"}
    as_profile(client, member)
    items = client.get(url, params=params).json()["items"]
    assert len(items) == 8
    for item in items:
        assert client.get(f"/api/covers/{item['cover_id']}").status_code == 200
    prios = _fetches(fake)
    assert [prios[f"k{i}.png"] for i in range(6)] == [Priority.INTERACTIVE] * 6
    assert [prios[f"k{i}.png"] for i in (6, 7)] == [Priority.PREFETCH] * 2


def test_a_cover_never_listed_is_interactive(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    _, track, _ = factories.seed_fake(conn, "fake-manga", "en")
    assert track.cover_url
    svc = get_catalog_service(SimpleNamespace(app=app))  # type: ignore[arg-type]
    cid = catalog_read.cover_id_for(track.source_id, track.cover_url)
    assert svc.cover_priority(cid) == Priority.INTERACTIVE


def test_two_cold_loads_make_one_adapter_call(
    client: TestClient, app: FastAPI, conn: Any, member: ProfileRow, owner: ProfileRow
) -> None:
    """Phase-2 LATER 5: E43 is single-flight per (source, page), whatever the profile filters are."""
    import threading
    import time as _time

    from oneshelf.library.latest import LatestService

    fake = next(s for s in [app.state.registry.get("fake")])
    real = fake.latest
    calls = {"n": 0}

    def slow(page: int, *, ticket: Ticket | None = None) -> SearchResult:
        calls["n"] += 1
        _time.sleep(0.3)
        return real(page)

    fake.latest = slow  # type: ignore[method-assign]
    svc = LatestService(get_catalog_service_for(app))
    out: list[object] = []

    def load(profile_id: str) -> None:
        from oneshelf.db.connection import connect

        c = connect(app.state.config.db_path)
        try:
            out.append(svc.latest(c, profile_id, "fake", 1))
        finally:
            c.close()

    threads = [threading.Thread(target=load, args=(p,)) for p in (member.id, owner.id)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert calls["n"] == 1 and len(out) == 2


def get_catalog_service_for(app: FastAPI) -> Any:
    from types import SimpleNamespace

    return get_catalog_service(SimpleNamespace(app=app))  # type: ignore[arg-type]
