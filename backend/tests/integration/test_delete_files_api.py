"""E52/E53: owner-only delete of local files. Shelf and progress are untouched (INV-10); an unmounted disk -> 503 (INV-18)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.files.content import ContentStoreImpl
from oneshelf.files.types import StagedFile
from oneshelf.library import catalog_local
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from tests import factories


class Setup:
    def __init__(self, client: TestClient, conn: Any, config: Config) -> None:
        self.client, self.conn, self.config = client, conn, config
        self.store: ContentStoreImpl = client.app.state.content_store  # type: ignore[attr-defined]
        self.work = factories.make_work(conn)
        self.track = factories.make_track(conn, self.work.id)
        self.units = factories.make_units(conn, self.track.id, 3)

    def add_file(self, unit_id: str, n: int) -> None:
        data = b"PK\x03\x04" + bytes([n]) * 10
        p = self.store.staging_dir(f"job{n}") / "x.cbz"
        p.write_bytes(data)
        staged = StagedFile(p, "cbz", len(data), hashlib.sha256(data).hexdigest(), ("0001.jpg",), 1)
        self.store.commit(
            self.conn, staged, unit_id=unit_id, target_rel=f"library/s/w/c{n}.cbz", origin="download"
        )

    def rows(self, table: str) -> int:
        return int(self.conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608


@pytest.fixture
def setup(client: TestClient, conn: Any, config: Config) -> Setup:
    return Setup(client, conn, config)


def test_delete_files_keeps_shelf_and_progress(
    setup: Setup, owner: ProfileRow, member: ProfileRow, as_owner: Callable[[TestClient], str]
) -> None:
    """INV-10."""
    u = setup.units
    setup.add_file(u[0].id, 1)
    now = clock.now_iso()
    for p in (owner, member):
        setup.conn.execute(
            "INSERT INTO shelf_entries(profile_id, work_id, added_at, updated_at) VALUES (?,?,?,?)",
            (p.id, setup.work.id, now, now),
        )
        setup.conn.execute(
            "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at)"
            " VALUES (?,?,?,?,1,?)",
            (p.id, u[0].id, setup.work.id, "read", now),
        )
    as_owner(setup.client)
    r = setup.client.delete(f"/api/files/units/{u[0].id}")
    assert r.status_code == 204 and r.content == b""
    assert setup.rows("local_files") == 0 and setup.rows("file_ops") == 0
    assert not (setup.config.content_dir / "library/s/w/c1.cbz").exists()
    assert setup.rows("shelf_entries") == 2 and setup.rows("reading_state") == 2
    assert setup.rows("units") == 3 and setup.rows("works") == 1
    assert setup.client.app.state.local_index.get(u[0].id) is None  # type: ignore[attr-defined]


def test_removing_from_shelf_keeps_files(
    setup: Setup, member: ProfileRow, as_profile: Callable[..., str]
) -> None:
    setup.add_file(setup.units[0].id, 1)
    as_profile(setup.client, member)
    assert setup.client.put(f"/api/shelf/{setup.work.id}", json={}).status_code == 201
    assert setup.client.delete(f"/api/shelf/{setup.work.id}").status_code == 204
    assert setup.rows("local_files") == 1
    assert (setup.config.content_dir / "library/s/w/c1.cbz").exists()


def test_e52_unit_without_a_file_is_404(setup: Setup, as_owner: Callable[[TestClient], str]) -> None:
    setup.store.staging_dir("x")  # adopt the root
    as_owner(setup.client)
    r = setup.client.delete(f"/api/files/units/{setup.units[0].id}")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"
    assert setup.client.delete("/api/files/units/nope").status_code == 404


def test_e52_unmounted_root_is_503_and_nothing_changes(
    setup: Setup, as_owner: Callable[[TestClient], str]
) -> None:
    """INV-18."""
    setup.add_file(setup.units[0].id, 1)
    (setup.config.content_dir / defaults.ROOT_MARKER_NAME).unlink()
    as_owner(setup.client)
    r = setup.client.delete(f"/api/files/units/{setup.units[0].id}")
    assert r.status_code == 503 and r.json()["code"] == "STORAGE_UNAVAILABLE"
    assert setup.rows("local_files") == 1 and setup.rows("file_ops") == 0
    assert (setup.config.content_dir / "library/s/w/c1.cbz").exists()
    assert setup.client.app.state.local_index.get(setup.units[0].id) is not None  # type: ignore[attr-defined]
    r = setup.client.delete(f"/api/files/works/{setup.work.id}")
    assert r.status_code == 503 and r.json()["code"] == "STORAGE_UNAVAILABLE"


def test_e53_deletes_every_local_file_of_the_work_and_counts(
    setup: Setup, as_owner: Callable[[TestClient], str]
) -> None:
    u = setup.units
    setup.add_file(u[0].id, 1)
    setup.add_file(u[2].id, 3)
    other = factories.make_work(setup.conn)
    other_unit = factories.make_units(setup.conn, factories.make_track(setup.conn, other.id).id, 1)[0]
    setup.add_file(other_unit.id, 9)
    as_owner(setup.client)
    r = setup.client.delete(f"/api/files/works/{setup.work.id}")
    assert r.status_code == 200 and r.json() == {"deleted": 2}
    assert setup.rows("local_files") == 1 and setup.rows("file_ops") == 0
    assert setup.client.delete(f"/api/files/works/{setup.work.id}").json() == {"deleted": 0}
    assert setup.client.delete("/api/files/works/nope").status_code == 404


def test_a_member_cannot_delete_files(
    setup: Setup, member: ProfileRow, owner: ProfileRow, as_profile: Callable[..., str]
) -> None:
    setup.add_file(setup.units[0].id, 1)
    as_profile(setup.client, member)
    for url in (f"/api/files/units/{setup.units[0].id}", f"/api/files/works/{setup.work.id}"):
        r = setup.client.delete(url)
        assert r.status_code == 403 and r.json()["code"] == "OWNER_REQUIRED"
    as_profile(setup.client, owner)  # locked
    assert setup.client.delete(f"/api/files/units/{setup.units[0].id}").status_code == 401
    assert setup.rows("local_files") == 1


def test_e50_counts_files_and_bytes(setup: Setup, as_owner: Callable[[TestClient], str]) -> None:
    setup.add_file(setup.units[0].id, 1)
    setup.add_file(setup.units[1].id, 2)
    as_owner(setup.client)
    body = setup.client.get("/api/storage").json()
    assert body["content_files"] == 2 and body["content_bytes"] == 2 * 14
    assert body["roots"][2]["state"] == "ok"


_REFERENCES = {
    "tags": ("put", "/api/works/{work}/tags", {"names": ["x"]}),
    "note": ("put", "/api/works/{work}/note", {"text": "hi", "base_revision": 0}),
    "collection": ("put", "/api/collections/{collection}/items/{work}", None),
    "correction": ("put", "/api/works/{work}/correction", {"title": "Mine"}),
    "bookmark": (
        "post",
        "/api/units/{unit}/bookmarks",
        {"op_id": "op-000000000001", "locator": {"type": "pages", "page_index": 0, "page_count": 1}},
    ),
}


@pytest.mark.parametrize("reference", [*_REFERENCES, "reading_history"])
def test_deleting_a_referenced_local_file_keeps_the_catalogue_rows(
    setup: Setup, owner: ProfileRow, as_owner: Callable[[TestClient], str], reference: str
) -> None:
    """A local work nobody shelved or read still has other rows pointing at it: no FK failure, rows stay."""
    work = factories.make_work(setup.conn)
    track = factories.make_track(setup.conn, work.id, source_id="local")
    unit = factories.make_units(setup.conn, track.id, 1)[0]
    setup.add_file(unit.id, 1)
    as_owner(setup.client)
    if reference == "reading_history":
        now = clock.now_iso()
        setup.conn.execute(
            "INSERT INTO reading_history(profile_id, id, unit_id, work_id, started_at, ended_at, active_s)"
            " VALUES (?,?,?,?,?,?,1)",
            (owner.id, "h1", unit.id, work.id, now, now),
        )
    else:
        method, url, body = _REFERENCES[reference]
        collection = ""
        if reference == "collection":
            made = setup.client.post("/api/collections", json={"op_id": "op-000000000002", "name": "c"})
            collection = made.json()["id"]
        url = url.format(work=work.id, unit=unit.id, collection=collection)
        r = setup.client.request(method, url, json=body)
        assert r.status_code < 300, r.text
    r = setup.client.delete(f"/api/files/works/{work.id}")
    assert r.status_code == 200, r.text
    assert setup.conn.execute("SELECT 1 FROM units WHERE id = ?", (unit.id,)).fetchone() is not None


def test_remove_created_keeps_rows_a_profile_references(setup: Setup, owner: ProfileRow) -> None:
    """The undo of a failed import must not trip over a tag on the work."""
    work = factories.make_work(setup.conn)
    track = factories.make_track(setup.conn, work.id, source_id="local")
    unit = factories.make_units(setup.conn, track.id, 1)[0]
    setup.conn.execute(
        "INSERT INTO work_corrections(profile_id, work_id, content_type, updated_at) VALUES (?,?,'book',?)",
        (owner.id, work.id, clock.now_iso()),
    )
    catalog_local.remove_created(setup.conn, unit.id)
    assert setup.conn.execute("SELECT 1 FROM units WHERE id = ?", (unit.id,)).fetchone() is None
    assert setup.conn.execute("SELECT 1 FROM works WHERE id = ?", (work.id,)).fetchone() is not None
