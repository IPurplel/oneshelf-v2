"""ARCHITECTURE 4.5: the per-profile content filter on every catalogue entry point (FakeAdapter fake-ecchi = erotica)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.config import Config
from oneshelf.profiles.models import ProfileRow
from tests import factories
from tests.integration._catalog_helpers import count, fake_of, set_filter

AsProfile = Callable[..., str]


def keys(c: TestClient, q: str = "fake") -> list[str]:
    r = c.get("/api/sources/fake/search", params={"q": q})
    assert r.status_code == 200
    return [i["source_key"] for i in r.json()["items"]]


def resolve(c: TestClient, key: str) -> Any:
    return c.post("/api/works/resolve", json={"source_id": "fake", "source_key": key, "language": "en"})


def test_default_filter_hides_erotica_and_passes_it_upstream(
    client: TestClient, app: FastAPI, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    got = keys(client)
    assert "fake-manga" in got and "fake-ecchi" not in got
    assert fake_of(app).search_calls[-1]["content_ratings"] == ["safe", "suggestive"]


def test_search_reports_how_many_results_the_filter_hid(
    client: TestClient,
    app: FastAPI,
    conn: Any,
    member: ProfileRow,
    as_profile: AsProfile,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The ratings go upstream, so a source normally never returns a hidden work; the count is of the ones the
    local re-check (4.5) still had to drop, here a source that ignores the ``content_ratings`` hint."""
    fake = fake_of(app)
    real = fake.search
    monkeypatch.setattr(
        fake, "search", lambda q, page, *, languages, content_ratings=None: real(q, page, languages=languages)
    )
    as_profile(client, member)
    q = {"q": "fake"}
    first = client.get("/api/sources/fake/search", params=q).json()
    assert first["hidden_by_filter"] >= 1 and "fake-ecchi" not in [i["source_key"] for i in first["items"]]
    assert (
        client.get("/api/sources/fake/search", params=q).json()["hidden_by_filter"]
        == first["hidden_by_filter"]
    )
    set_filter(conn, member.id, ["safe", "suggestive", "erotica"])
    wide = client.get("/api/sources/fake/search", params=q).json()
    assert wide["hidden_by_filter"] == 0 and "fake-ecchi" in [i["source_key"] for i in wide["items"]]


def test_search_without_hidden_results_reports_zero(
    client: TestClient, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    assert client.get("/api/sources/fake/search", params={"q": "fake"}).json()["hidden_by_filter"] == 0


def test_owner_widens_member_filter_and_owner_is_unaffected(
    client: TestClient,
    app: FastAPI,
    conn: Any,
    owner: ProfileRow,
    member: ProfileRow,
    as_profile: AsProfile,
    as_owner: Callable[[TestClient], str],
) -> None:
    as_profile(client, member)
    assert "fake-ecchi" not in keys(client)
    set_filter(conn, member.id, ["safe", "suggestive", "erotica"])
    assert "fake-ecchi" in keys(client)
    assert fake_of(app).search_calls[-1]["content_ratings"] == ["safe", "suggestive", "erotica"]
    as_owner(client)
    assert "fake-ecchi" not in keys(client)  # the owner's own (default) filter


def test_resolve_outside_filter_is_404_and_writes_nothing(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    r = resolve(client, "fake-ecchi")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert count(conn, "works") == 0 and count(conn, "tracks") == 0


def test_existing_erotica_work_is_404_for_member_200_for_allowed(
    client: TestClient,
    conn: Any,
    owner: ProfileRow,
    member: ProfileRow,
    as_profile: AsProfile,
) -> None:
    allowed = factories.make_profile(conn, name="Allowed")
    set_filter(conn, allowed.id, ["safe", "suggestive", "erotica"])
    as_profile(client, allowed)
    r = resolve(client, "fake-ecchi")
    assert r.status_code == 201
    wid, tid = r.json()["work_id"], r.json()["track_id"]
    assert client.get(f"/api/works/{wid}").status_code == 200
    assert client.get(f"/api/works/{wid}").json()["content_rating"] == "erotica"

    as_profile(client, member)
    assert resolve(client, "fake-ecchi").status_code == 404  # existing work, outside the filter
    for method, url, body in (
        ("get", f"/api/works/{wid}", None),
        ("get", f"/api/works/{wid}/languages", None),
        ("post", f"/api/works/{wid}/tracks", {"source_id": "fake", "language": "en"}),
        ("get", f"/api/tracks/{tid}/units", None),
        ("post", f"/api/tracks/{tid}/refresh", None),
    ):
        r2 = getattr(client, method)(url, **({"json": body} if body else {}))
        assert r2.status_code == 404, url

    as_profile(client, allowed)
    assert client.get(f"/api/works/{wid}/languages").status_code == 200
    assert client.get(f"/api/tracks/{tid}/units").status_code == 200
    assert client.post(f"/api/tracks/{tid}/refresh").status_code == 200


def test_unrated_source_is_never_filtered(
    client: TestClient, conn: Any, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    set_filter(conn, member.id, ["safe"])
    r = resolve(client, "fake-book")  # books carry no rating
    assert r.status_code == 201


def test_gutenberg_is_not_filtered(tmp_path: Path) -> None:
    import gzip

    from oneshelf.app import create_app
    from oneshelf.sources.gutenberg import GutenbergAdapter
    from oneshelf.sources.registry_core import SimpleRegistry
    from tests.fakes.source_http import FakeResponse, FakeSourceHttp

    fx = Path(__file__).parent.parent / "fixtures" / "sources" / "gutenberg" / "pg_catalog_sample.csv"
    probe = GutenbergAdapter(http=FakeSourceHttp(), index_dir=tmp_path / "idx")
    http = FakeSourceHttp(
        {
            ("GET", "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"): FakeResponse(
                gzip.compress(fx.read_bytes()), media_type="application/gzip"
            )
        },
        classes=probe.host_classes,
    )
    g = GutenbergAdapter(http=http, index_dir=tmp_path / "idx")
    g.start_build()
    assert g.wait_built(10)
    app = create_app(Config(data_dir=tmp_path / "data"), registry=SimpleRegistry([g]))
    from oneshelf.core import clock
    from oneshelf.db.connection import connect

    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(app.state.config.db_path)
        p = factories.make_profile(conn)
        set_filter(conn, p.id, ["safe"])
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        r = c.get("/api/sources/gutenberg/search", params={"q": "dracula"})
        assert [i["source_key"] for i in r.json()["items"]] == ["345"]
        res = c.post("/api/works/resolve", json={"source_id": "gutenberg", "source_key": "345"})
        assert res.status_code == 201
        d = c.get(f"/api/works/{res.json()['work_id']}").json()
        assert d["content_rating"] is None and d["content_type"] == "book"
        u = c.get(f"/api/tracks/{res.json()['track_id']}/units").json()
        assert [x["unit_type"] for x in u["units"]] == ["one_shot"]
        conn.close()
        _ = clock


@pytest.mark.parametrize("bad", ["content_ratings"])
def test_content_ratings_is_not_a_source_setting_e19(
    client: TestClient, owner: ProfileRow, as_owner: Callable[[TestClient], str], bad: str
) -> None:
    as_owner(client)
    r = client.patch("/api/sources/fake", json={"settings": {bad: ["safe"]}})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_FAILED"
