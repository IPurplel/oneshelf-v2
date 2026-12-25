"""SCP is horror and part of it is adult: what a profile's content filter (ARCHITECTURE 4.5) lets through, end to
end over the API with the real adapter."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.sources.registry_core import SimpleRegistry
from oneshelf.sources.scp import ScpAdapter
from tests import factories
from tests.fakes.source_http import FakeResponse, FakeSourceHttp
from tests.integration._catalog_helpers import count, set_filter
from tests.unit.sources.test_scp import ADULT, SITE, TALES, _fx, _http

ADULT_PAGE = "intrinsic-motivation"  # a tale the test's adult list names
HORROR_PAGE = "scp-173"
ALL = ["safe", "suggestive", "erotica"]


def _scp_http() -> FakeSourceHttp:
    http = _http()
    link = f'<li><a href="/{ADULT_PAGE}">Intrinsic Motivation</a></li>'
    page = f'<div id="page-content"><div class="list-pages-box"><ol>{link}</ol></div></div>'
    http.add("GET", ADULT, FakeResponse(f"<html><body>{page}</body></html>".encode(), media_type="text/html"))
    http.add(
        "GET",
        TALES,
        FakeResponse(f"<html><body>{page}</body></html>".encode(), media_type="text/html"),
    )
    http.add("GET", f"{SITE}/{ADULT_PAGE}", _fx(f"{ADULT_PAGE}.html"))
    return http


@pytest.fixture
def api(tmp_path: Path) -> Iterator[tuple[TestClient, Any]]:
    config = Config(data_dir=tmp_path / "data")
    adapter = ScpAdapter(data_dir=tmp_path / "idx", work_dir=tmp_path / "build", http=_scp_http())
    adapter.start_build()
    assert adapter.wait_built(10)
    app = create_app(config, registry=SimpleRegistry([adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        yield c, conn
        conn.close()


def _as(c: TestClient, conn: Any, ratings: list[str] | None) -> None:
    p = factories.make_profile(conn, name=f"p-{ratings and len(ratings)}")
    if ratings is not None:
        set_filter(conn, p.id, ratings)
    c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))


def _found(c: TestClient, q: str) -> list[str]:
    r = c.get("/api/sources/scp/search", params={"q": q})
    assert r.status_code == 200, r.text
    return [i["source_key"] for i in r.json()["items"]]


def _resolve(c: TestClient, key: str) -> Any:
    return c.post("/api/works/resolve", json={"source_id": "scp", "source_key": key, "language": "en"})


def _until_ready(c: TestClient, url: str) -> int:
    end = time.monotonic() + 10
    while (r := c.get(url)).status_code == 202 and time.monotonic() < end:
        time.sleep(0.02)
    return r.status_code


@pytest.mark.parametrize(
    ("ratings", "horror", "adult"),
    [(["safe"], False, False), (None, True, False), (ALL, True, True)],
    ids=["safe-only", "default", "everything"],
)
def test_search_pasted_links_and_opening_follow_the_filter(
    api: tuple[TestClient, Any], ratings: list[str] | None, horror: bool, adult: bool
) -> None:
    c, conn = api
    _as(c, conn, ratings)
    for key, words, shown in ((HORROR_PAGE, "sculpture", horror), (ADULT_PAGE, "intrinsic", adult)):
        assert (key in _found(c, words)) is shown
        assert (_found(c, f"{SITE}/{key}") == [key]) is shown
        assert _resolve(c, key).status_code == (201 if shown else 404)
    assert count(conn, "works") == horror + adult
    # Discover and Home are filled from a source's latest list, and SCP has none to give
    latest = c.get("/api/sources/scp/latest")
    assert not latest.is_success and "items" not in latest.json()


def test_a_work_another_profile_opened_stays_hidden_by_its_address(api: tuple[TestClient, Any]) -> None:
    c, conn = api
    _as(c, conn, ALL)
    opened = {key: _resolve(c, key).json() for key in (HORROR_PAGE, ADULT_PAGE)}
    units = {
        key: c.get(f"/api/tracks/{o['track_id']}/units").json()["units"][0]["id"] for key, o in opened.items()
    }
    for unit_id in units.values():  # both books are in the shared cache now
        assert _until_ready(c, f"/api/reader/units/{unit_id}/book") == 200
        assert _until_ready(c, f"/api/reader/units/{unit_id}/book/spine/0") == 200
    for ratings, hidden in ((None, [ADULT_PAGE]), (["safe"], [HORROR_PAGE, ADULT_PAGE])):
        _as(c, conn, ratings)
        for key, o in opened.items():
            want = 404 if key in hidden else 200
            assert c.get(f"/api/works/{o['work_id']}").status_code == want
            assert c.get(f"/api/tracks/{o['track_id']}/units").status_code == want
            unit = f"/api/reader/units/{units[key]}"
            for url in (unit, f"{unit}/book", f"{unit}/book/spine/0"):
                assert c.get(url).status_code == want, url
