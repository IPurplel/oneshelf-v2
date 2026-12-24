"""A source taken out of the app leaves everyone's library behind it: the shelf entry shows, the work page opens, what
was downloaded reads, and the rest says it cannot be opened (ARCHITECTURE INV-10, INV-11)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from oneshelf.config import Config
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests.integration.test_phase3_exit import (
    download,
    home,
    run,
    seed_units,
    sign_in,
    until_ready,
    wait_jobs,
)


def _before(tmp_path: Path) -> tuple[Config, dict[str, str], str, list[Any]]:
    """A member's shelf, progress and one downloaded chapter, all made while the source existed."""
    config = home(tmp_path)
    with run(config, SimpleRegistry([FakeAdapter()])) as c:
        sign_in(c, config, "Member")
        units = seed_units(config, "fake-manga")
        work = c.get(f"/api/reader/units/{units[0].id}").json()["work"]["id"]
        assert c.put(f"/api/shelf/{work}", json={}).status_code in (200, 201)
        wait_jobs(config, download(c, [units[0].id]))
        cookies = dict(c.cookies)
    return config, cookies, work, units


def _after(config: Config, cookies: dict[str, str]) -> TestClient:
    c = run(config, SimpleRegistry([]))
    for k, v in cookies.items():
        c.cookies.set(k, v)
    return c


def test_the_library_of_a_removed_source_still_shows_and_opens(tmp_path: Path) -> None:
    config, cookies, work, units = _before(tmp_path)
    with _after(config, cookies) as c:
        assert [e["work"]["id"] for e in c.get("/api/shelf").json()["items"]] == [work]
        detail = c.get(f"/api/works/{work}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["details_pending"] is False
        track = detail.json()["tracks"][0]["id"]

        listed = c.get(f"/api/tracks/{track}/units")
        assert listed.status_code == 200, listed.text
        by_id = {u["id"]: u for u in listed.json()["units"]}
        assert set(by_id) == {u.id for u in units}
        assert by_id[units[0].id]["availability"] == "available" and by_id[units[0].id]["local"] == "ready"
        assert {u["availability"] for i, u in by_id.items() if i != units[0].id} == {"unavailable"}
        assert c.post(f"/api/tracks/{track}/refresh").status_code == 200
        assert c.get(f"/api/works/{work}/languages").json() == {"items": []}

        assert c.get(f"/api/reader/units/{units[0].id}").json()["kind"] == "pages"
        assert until_ready(c, f"/api/reader/units/{units[0].id}/pages").json()["count"] >= 1
        assert c.get(f"/api/reader/units/{units[1].id}").json()["kind"] == "unavailable"


def test_nothing_new_is_downloaded_from_a_removed_source(tmp_path: Path) -> None:
    config, cookies, work, units = _before(tmp_path)
    with _after(config, cookies) as c:
        track = c.get(f"/api/works/{work}").json()["tracks"][0]["id"]
        r = c.post("/api/files/downloads", json={"track_id": track, "scope": "all"})
        assert r.status_code == 200, r.text
        assert r.json()["created"] == []
        reasons = {s["unit_id"]: s["reason"] for s in r.json()["skipped"]}
        assert set(reasons) == {u.id for u in units} and reasons[units[1].id] == "not_readable"


def test_who_a_removed_source_was_hidden_from_can_still_be_saved(tmp_path: Path) -> None:
    config = home(tmp_path)
    with run(config, SimpleRegistry([FakeAdapter()])) as c:
        member = sign_in(c, config, "Member")
        owner = sign_in(c, config, "Owner", owner=True)
        assert owner != member
        url = f"/api/profiles/{member}/hidden-sources"
        assert c.put(url, json={"source_ids": ["fake"]}).status_code == 200
        cookies = dict(c.cookies)
    with _after(config, cookies) as c:
        kept = c.get(url).json()  # the editor sends back everything it was given
        assert kept == {"source_ids": ["fake"]}
        assert c.put(url, json=kept).status_code == 200
        assert c.put(url, json={"source_ids": ["fake", "nope"]}).status_code == 422
