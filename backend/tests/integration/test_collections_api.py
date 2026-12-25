"""Resolve a collection title into a track, then open the generated EPUB through the real reader endpoints."""

import time
from pathlib import Path

from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.collections import CollectionAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.source_http import FakeResponse, FakeSourceHttp
from tests.integration.test_safahat_api import units


def test_find_and_read_arabic_text(tmp_path: Path) -> None:
    adapter = CollectionAdapter("adab")
    work = defaults.COLLECTIONS["adab"]["works"][0]
    html = '<div id="work-body"><p data-excerpt-line="0">نص عربي للتجربة</p></div>'
    adapter.bind_http(
        FakeSourceHttp({("GET", work["url"]): FakeResponse(html.encode())}, classes=adapter.host_classes)
    )
    config = Config(data_dir=tmp_path / "data")
    app = create_app(config, registry=SimpleRegistry([adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        conn = connect(config.db_path)
        try:
            profile = factories.make_profile(conn)
            client.cookies.set("oneshelf_session", factories.make_session(conn, profile.id))
        finally:
            conn.close()
        results = client.get("/api/sources/adab/search", params={"q": work["title"]}).json()
        hit = results["items"][0]
        assert not hit.get("source_url")
        r = client.post(
            "/api/works/resolve",
            json={"source_id": "adab", "source_key": hit["source_key"], "language": "ar"},
        )
        assert r.status_code == 201
        (unit,) = units(client, r.json()["track_id"])["units"]
        assert unit["availability"] == "available" and not unit.get("external_url")
        url = f"/api/reader/units/{unit['id']}"
        ctx = client.get(url).json()
        assert ctx["kind"] == "epub" and not ctx.get("source_url")
        deadline = time.monotonic() + 5
        while True:
            r = client.get(url + "/book")
            if r.status_code != 202 or time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        assert r.status_code == 200 and r.json()["spine"]
