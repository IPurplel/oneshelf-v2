"""Open Hadith Data over the reader API: the archive through the real governed stack, a hadith search, resolve,
one unit, and the EPUB read as one spine item per chapter."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.settings import defaults
from oneshelf.sources.openhadith import OpenHadithAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.sources._http_helpers import Rig
from tests.unit.sources.test_openhadith import URL, first_word, tarball


@pytest.fixture
def api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, list[str]]]:
    monkeypatch.setattr(
        defaults, "SOURCES_OFF_BY_POLICY", ()
    )  # the adapter still works when the owner switches it on
    log: list[str] = []
    body = tarball()

    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        log.append(str(req.url))
        return httpx.Response(200, content=body, headers={"content-type": "application/x-gzip"})

    adapter = OpenHadithAdapter(data_dir=tmp_path / "idx", work_dir=tmp_path / "work")
    rig = Rig(tmp_path / "rig", handle, hosts=defaults.OPENHADITH_HOSTS, classes=adapter.host_classes)
    adapter.bind_http(rig.http)
    adapter.start_build()
    assert adapter.wait_built(10)
    config = Config(data_dir=tmp_path / "data")
    app = create_app(config, registry=SimpleRegistry([adapter]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        yield c, log
        conn.close()


def test_search_resolve_and_read(api: tuple[TestClient, list[str]]) -> None:
    c, log = api
    found = c.get("/api/sources/openhadith/search", params={"q": "الأعمال بالنيات"}).json()["items"]
    assert "bukhari" in [i["source_key"] for i in found]
    r = c.post(
        "/api/works/resolve", json={"source_id": "openhadith", "source_key": "bukhari", "language": "ar"}
    )
    assert r.status_code == 201
    work = c.get(f"/api/works/{r.json()['work_id']}").json()
    assert work["title"] == "صحيح البخاري"
    track = r.json()["track_id"]
    units = c.get(f"/api/tracks/{track}/units").json()
    end = time.monotonic() + 10
    while units["catalog"]["refreshing"] and time.monotonic() < end:
        time.sleep(0.05)
        units = c.get(f"/api/tracks/{track}/units").json()
    (unit,) = units["units"]
    assert c.get(f"/api/reader/units/{unit['id']}").json()["kind"] == "epub"
    man = c.get(f"/api/reader/units/{unit['id']}/book")
    while man.status_code == 202 and time.monotonic() < end + 10:
        time.sleep(0.02)
        man = c.get(f"/api/reader/units/{unit['id']}/book")
    assert man.status_code == 200
    page = c.get(man.json()["spine"][0]["url"])
    assert page.status_code == 200 and first_word("Sahih_Al-Bukhari") in page.text
    assert log == [URL]
