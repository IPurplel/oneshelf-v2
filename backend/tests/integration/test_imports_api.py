"""E54 PUT /api/files/imports: owner only, streamed to the content disk, validated on the ImportWorker."""

from __future__ import annotations

import importlib
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.files import jobs_repo
from oneshelf.files.cbz import ComicInfo
from oneshelf.files.importer import ImportWorker
from oneshelf.files.local_index import LocalIndex
from oneshelf.profiles.models import ProfileRow
from oneshelf.reader.pdf_types import FakePdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.local import LocalAdapter, LocalTitles
from oneshelf.sources.registry_core import SimpleRegistry
from tests.fakes.content_store import FakeContentStore

build: Any = importlib.import_module("tests.fixtures.import.build")
AsProfile = Callable[..., str]


class Stack:
    def __init__(
        self, client: TestClient, store: FakeContentStore, index: LocalIndex, titles: LocalTitles
    ) -> None:
        self.client, self.store, self.index, self.titles = client, store, index, titles


@pytest.fixture
def stack(config: Config, tmp_path: Path) -> Iterator[Stack]:
    index, titles = LocalIndex(), LocalTitles()
    reg = SimpleRegistry([FakeAdapter(), LocalAdapter(index, titles)])
    app = create_app(config, registry=reg, pdf_renderer=FakePdfRenderer())
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        store = FakeContentStore(tmp_path / "content", index)
        worker = ImportWorker(config, store, index, titles, app.state.caches, FakePdfRenderer())
        worker.start()
        app.state.content_store = store
        app.state.import_worker = worker
        app.state.local_index = index
        yield Stack(c, store, index, titles)
        worker.stop()


@pytest.fixture
def owner_c(stack: Stack, owner: ProfileRow, as_profile: AsProfile) -> TestClient:
    as_profile(stack.client, owner, pin_verified_at=clock.now_iso())
    return stack.client


def put(c: TestClient, data: bytes, name: str = "a.cbz", **params: str) -> Any:
    return c.put("/api/files/imports", params={"name": name, **params}, content=data)


def wait_for(c: TestClient, job_id: str, config: Config, state: str = "done") -> Any:
    conn = connect(config.db_path)
    try:
        for _ in range(200):
            job = jobs_repo.get(conn, job_id)
            if job is not None and job.state in ("done", "failed"):
                break
            time.sleep(0.05)
        assert job is not None and job.state == state, job
        return job
    finally:
        conn.close()


def test_a_member_is_refused(stack: Stack, member: ProfileRow, as_profile: AsProfile) -> None:
    as_profile(stack.client, member)
    assert put(stack.client, build.cbz(1)).status_code == 403
    assert stack.store.commits == []


def test_a_locked_owner_is_refused(stack: Stack, owner: ProfileRow, as_profile: AsProfile) -> None:
    as_profile(stack.client, owner)
    assert put(stack.client, build.cbz(1)).status_code == 401


def test_upload_then_the_job_is_done_and_the_work_is_listed(
    owner_c: TestClient, stack: Stack, config: Config
) -> None:
    data = build.cbz(3, info=ComicInfo(series="Imported", number="1", language_iso="en"))
    r = put(owner_c, data, "ch1.cbz")
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["kind"] == "import" and body["mine"] is True and body["total_bytes"] == len(data)
    job = wait_for(owner_c, body["id"], config)
    assert job.unit_id and stack.index.get(job.unit_id) is not None
    hits = owner_c.get("/api/sources/local/search", params={"q": "imported"}).json()["items"]
    assert [h["title"] for h in hits] == ["Imported"]
    # the work opens through the catalogue as a local track with its unit
    conn = connect(config.db_path)
    try:
        tid = conn.execute("SELECT id FROM tracks WHERE source_id='local'").fetchone()["id"]
    finally:
        conn.close()
    units = owner_c.get(f"/api/tracks/{tid}/units").json()
    assert [u["id"] for u in units["units"]] == [job.unit_id]


def test_appending_to_a_chosen_work(owner_c: TestClient, stack: Stack, config: Config) -> None:
    j1 = wait_for(owner_c, put(owner_c, build.cbz(1), "a.cbz").json()["id"], config)
    conn = connect(config.db_path)
    try:
        wid = conn.execute(
            "SELECT t.work_id FROM units u JOIN tracks t ON t.id=u.track_id WHERE u.id=?", (j1.unit_id,)
        ).fetchone()["work_id"]
    finally:
        conn.close()
    j2 = wait_for(owner_c, put(owner_c, build.cbz(1), "b.cbz", work_id=wid).json()["id"], config)
    conn = connect(config.db_path)
    try:
        orders = [
            r["source_order"]
            for r in conn.execute(
                "SELECT source_order FROM units WHERE id IN (?, ?) ORDER BY source_order",
                (j1.unit_id, j2.unit_id),
            )
        ]
    finally:
        conn.close()
    assert orders == [0.0, 1.0]


def test_a_work_id_that_is_not_local_is_422(owner_c: TestClient) -> None:
    assert put(owner_c, build.cbz(1), work_id="nope").status_code == 422


def test_hostile_upload_fails_the_job_and_leaves_nothing(
    owner_c: TestClient, stack: Stack, config: Config
) -> None:
    fmt, make = build.HOSTILE["traversal"]
    r = put(owner_c, make(), f"x.{fmt}")
    assert r.status_code == 202
    job = wait_for(owner_c, r.json()["id"], config, "failed")
    assert job.error_code == "IMPORT_INVALID"
    assert stack.store.commits == [] and len(stack.index) == 0


def test_missing_content_length_is_411(owner_c: TestClient) -> None:
    def gen() -> Iterator[bytes]:
        yield build.cbz(1)

    r = owner_c.put("/api/files/imports", params={"name": "a.cbz"}, content=gen())
    assert r.status_code == 411


def test_oversized_content_length_is_413_before_reading(
    owner_c: TestClient, stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(defaults.IMPORT_MAX_BYTES, "cbz", 100)
    r = put(owner_c, b"PK\x03\x04" + b"x" * 500)
    assert r.status_code == 413 and r.json()["code"] == "IMPORT_TOO_LARGE"
    assert not (stack.store.root / ".oneshelf/staging").exists() or not any(
        (stack.store.root / ".oneshelf/staging").iterdir()
    )


def test_body_longer_than_declared_is_refused_and_cleaned(
    owner_c: TestClient, stack: Stack, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = build.cbz(1)
    r = owner_c.put(
        "/api/files/imports",
        params={"name": "a.cbz"},
        content=data,
        headers={"Content-Length": str(len(data) - 10)},
    )
    assert r.status_code >= 400
    staging = stack.store.root / ".oneshelf/staging"
    assert not staging.exists() or not any(staging.iterdir())


@pytest.mark.parametrize(
    "params",
    [
        {"name": "a.exe"},
        {"name": "a.cbz", "type": "pdf"},
        {"name": "x" * (defaults.IMPORT_NAME_MAX_CHARS + 1) + ".cbz"},
        {"name": "a.cbz", "direction": "sideways"},
    ],
)
def test_bad_parameters_are_422(owner_c: TestClient, params: dict[str, str]) -> None:
    assert owner_c.put("/api/files/imports", params=params, content=build.cbz(1)).status_code == 422


def test_magic_must_agree_with_the_declared_type(owner_c: TestClient, stack: Stack) -> None:
    r = put(owner_c, build.cbz(1), "a.pdf")
    assert r.status_code == 422 and r.json()["code"] == "IMPORT_INVALID"
    assert stack.store.commits == []


def test_a_full_content_disk_is_507(owner_c: TestClient, stack: Stack) -> None:
    stack.store.free_bytes = 10
    r = put(owner_c, build.cbz(1))
    assert r.status_code == 507 and r.json()["code"] == "STORAGE_FULL"


def test_an_unmounted_content_disk_is_503(owner_c: TestClient, stack: Stack) -> None:
    stack.store.set_state("unavailable")
    r = put(owner_c, build.cbz(1))
    assert r.status_code == 503 and r.json()["code"] == "STORAGE_UNAVAILABLE"


def test_local_source_is_hidden_per_profile(
    owner_c: TestClient,
    stack: Stack,
    member: ProfileRow,
    as_profile: AsProfile,
    config: Config,
    owner: ProfileRow,
) -> None:
    wait_for(
        owner_c, put(owner_c, build.cbz(1, info=ComicInfo(series="Secret")), "s.cbz").json()["id"], config
    )
    owner_c.put(f"/api/profiles/{member.id}/hidden-sources", json={"source_ids": ["local"]})
    as_profile(stack.client, member)
    assert stack.client.get("/api/sources/local/search", params={"q": "secret"}).status_code == 404


# ---- fix round B ---------------------------------------------------------------------------------------------
def test_failed_import_job_carries_reason(owner_c: TestClient, stack: Stack, config: Config) -> None:
    r = put(owner_c, build.HOSTILE["no_images"][1](), "x.cbz")
    assert r.status_code == 202
    wait_for(owner_c, r.json()["id"], config, "failed")
    jobs = owner_c.get("/api/files/jobs", params={"scope": "finished"}).json()["jobs"]
    assert [(j["error_code"], j["error_reason"]) for j in jobs] == [("IMPORT_INVALID", "no_images")]


def test_an_upload_disconnect_is_a_quiet_cancel(
    owner_c: TestClient, stack: Stack, config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    from starlette.requests import ClientDisconnect

    from oneshelf.api import imports as imports_api

    async def gone(*a: Any, **kw: Any) -> None:
        raise ClientDisconnect

    monkeypatch.setattr(imports_api, "_receive", gone)
    r = put(owner_c, build.cbz(1), "a.cbz")  # a server error would be re-raised by the TestClient
    assert r.status_code == 499
    conn = connect(config.db_path)
    try:
        (job,) = jobs_repo.list_for(conn, None, "finished")
    finally:
        conn.close()
    assert job.state == "cancelled" and job.error_code is None
    assert not (stack.store.root / ".oneshelf/staging" / job.id).exists()


def test_local_search_with_an_empty_query_lists_every_local_work(
    owner_c: TestClient, stack: Stack, config: Config
) -> None:
    for name, series in (("a.cbz", "Beta"), ("b.cbz", "Alpha")):
        data = build.cbz(1, info=ComicInfo(series=series, number="1", language_iso="en"))
        wait_for(owner_c, put(owner_c, data, name).json()["id"], config)
    r = owner_c.get("/api/sources/local/search", params={"q": ""})
    assert r.status_code == 200
    assert [i["title"] for i in r.json()["items"]] == ["Alpha", "Beta"]
    assert owner_c.get("/api/sources/local/search").status_code == 200  # q may be left out too
    assert (
        owner_c.get("/api/sources/fake/search", params={"q": ""}).status_code == 422
    )  # others still need one
