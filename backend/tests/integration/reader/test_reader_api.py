from __future__ import annotations

import hashlib
import zipfile
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.files.types import StagedFile
from oneshelf.sources.base import FetchedImage, Priority
from oneshelf.sources.fake import FakeAdapter
from tests.integration.reader.conftest import IMAGES, Seeded


def wait(client: TestClient) -> None:
    assert client.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]


def test_context_for_a_manga_chapter(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    s = seed()
    r = signed_in.get(f"/api/reader/units/{s.unit('fm-1').id}")
    assert r.status_code == 200
    body = r.json()
    assert body["kind"] == "pages" and body["page_source"] == "images"
    assert body["prev_unit_id"] is None and body["next_unit_id"] == s.unit("fm-2a").id  # group A preferred
    assert body["reading_direction"] == "rtl"
    assert body["attribution"] == "Fake Source · Group A"
    assert body["unit"]["groups"] == ["Group A"] and body["work"]["title"] == "Fake Manga"
    assert body["track"]["catalog"]["unit_count"] == 5
    wait(signed_in)


def test_context_for_external_and_unknown_units(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    s = seed()
    ext = signed_in.get(f"/api/reader/units/{s.unit('fm-3').id}").json()
    assert ext["kind"] == "external" and ext["page_source"] is None
    assert signed_in.get(f"/api/reader/units/{s.unit('fm-3').id}/pages").json()["code"] == "UNIT_NOT_READABLE"
    assert signed_in.get(f"/api/reader/units/{s.unit('fm-3').id}/pages/0").status_code == 409
    r = signed_in.get("/api/reader/units/nope")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_requires_a_profile(app_client: TestClient) -> None:
    assert app_client.get("/api/reader/units/x/pages/0").status_code in (401, 409)


def test_page_list_and_versioned_urls(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    uid = seed().unit("fm-1").id
    first = signed_in.get(f"/api/reader/units/{uid}/pages").json()
    assert first["count"] == 6 and first["version"] == "v1.orig" and first["from_cache"] is False
    assert first["pages"][2]["url"] == f"/api/reader/units/{uid}/pages/2?v=v1.orig"
    assert first["pages"][0]["aspect"] is None
    wait(signed_in)
    again = signed_in.get(f"/api/reader/units/{uid}/pages").json()
    assert again["from_cache"] is True and all(
        p["cached"] for p in again["pages"]
    )  # the rest of the chapter was prefetched


def test_page_headers_and_cache_tiers(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    uid = seed().unit("fm-1").id
    r = signed_in.get(f"/api/reader/units/{uid}/pages/0?v=v1.orig")
    assert r.status_code == 200 and r.headers["x-oneshelf-cache"] == "miss"
    assert r.headers["content-type"] == "image/png" and r.content[:4] == b"\x89PNG"
    assert r.headers["cache-control"] == "private, max-age=604800, immutable"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"] == "sandbox; default-src 'none'"
    assert all(
        k in r.headers["server-timing"] for k in ("wait;dur=", "fetch;dur=", "check;dur=", "disk;dur=")
    )
    r2 = signed_in.get(f"/api/reader/units/{uid}/pages/0?v=old.orig")  # a stale version still serves the page
    assert r2.status_code == 200 and r2.headers["x-oneshelf-cache"] == "ram" and r2.content == r.content
    wait(signed_in)
    assert [c[2] for c in fake.calls if c[0] == "fetch_page" and c[2] == 0] == [0]


def test_page_out_of_range_and_bad_hint(signed_in: TestClient, seed: Callable[..., Seeded]) -> None:
    uid = seed().unit("fm-1").id
    assert signed_in.get(f"/api/reader/units/{uid}/pages/99").status_code == 404
    assert signed_in.get(f"/api/reader/units/{uid}/pages/0?hint=bogus").status_code == 422


def test_hint_sets_the_priority(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    uid = seed().unit("fm-1").id
    signed_in.get(f"/api/reader/units/{uid}/pages/3?hint=near")
    signed_in.get(f"/api/reader/units/{uid}/pages/4?hint=ahead")
    prios = {c[2]: c[3] for c in fake.calls if c[0] == "fetch_page"}
    assert prios[3] == Priority.NEAR and prios[4] == Priority.AHEAD


def test_invalid_images_are_rejected_and_not_cached(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: Any
) -> None:
    uid = seed().unit("fm-1").id
    cases = {
        0: ("page.html", 502, "SOURCE_FAILED"),
        1: ("sample.svg", 502, "SOURCE_FAILED"),
        2: ("truncated.png", 502, "SOURCE_FAILED"),
        3: ("bomb.png", 502, "CONTENT_TOO_LARGE"),
    }

    def bad(unit_key: str, desc: Any, index: int, *, ticket: Any) -> FetchedImage:
        return FetchedImage((IMAGES / cases[index][0]).read_bytes(), "image/png")

    monkeypatch.setattr(fake, "fetch_page", bad)
    signed_in.get(f"/api/reader/units/{uid}/pages")
    wait(signed_in)
    for index, (_, status, code) in cases.items():
        r = signed_in.get(f"/api/reader/units/{uid}/pages/{index}")
        assert (r.status_code, r.json()["code"]) == (status, code), index
    caches = signed_in.app.state.caches  # type: ignore[attr-defined]
    assert not any(caches.pages.contains(f"page:{uid}:v1:orig:{i}") for i in cases)


def test_a_changed_descriptor_version_changes_the_urls(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter, monkeypatch: Any
) -> None:
    uid = seed().unit("fm-1").id
    assert signed_in.get(f"/api/reader/units/{uid}/pages").json()["version"] == "v1.orig"
    wait(signed_in)
    real = fake.page_descriptor

    def v2(unit_key: str, *, ticket: Any) -> Any:
        from dataclasses import replace

        return replace(real(unit_key, ticket=ticket), version="v2")

    monkeypatch.setattr(fake, "page_descriptor", v2)
    signed_in.app.state.caches.descriptors.evict(f"desc:{uid}:orig")  # type: ignore[attr-defined]
    body = signed_in.get(f"/api/reader/units/{uid}/pages").json()
    assert body["version"] == "v2.orig" and body["pages"][0]["url"].endswith("?v=v2.orig")
    assert body["pages"][0]["cached"] is False  # a new version is a new key
    wait(signed_in)


def test_a_source_error_on_the_descriptor_is_a_problem(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    from oneshelf.sources.base import SourceError

    uid = seed().unit("fm-1").id
    fake.fail_next("page_descriptor", SourceError("unavailable", "down", retry_after=7))
    r = signed_in.get(f"/api/reader/units/{uid}/pages")
    assert (
        r.status_code == 503 and r.json()["code"] == "SOURCE_UNAVAILABLE" and r.headers["retry-after"] == "7"
    )


def test_opening_another_unit_forgets_the_previous_units_queue(
    signed_in: TestClient, seed: Callable[..., Seeded], fake: FakeAdapter
) -> None:
    s = seed("fake-long")
    fetcher = signed_in.app.state.fetcher  # type: ignore[attr-defined]
    a, b = s.units[0].id, s.units[1].id
    from oneshelf.reader.fetcher import UnitRef
    from oneshelf.reader.prefetch import Job

    ref = UnitRef(a, "fake", s.units[0].source_key, "orig")
    fetcher.descriptor(ref, Priority.VIEW)  # page jobs queue as such only once the descriptor is cached
    fake.latency_s = 0.3
    signed_in.get(f"/api/reader/units/{a}/pages")
    fetcher.schedule(ref, [Job("page", ref, Priority.AHEAD, i, a) for i in range(6)])
    assert fetcher.queue_order(ref)  # workers are busy: some jobs of unit A are still queued
    signed_in.get(f"/api/reader/units/{b}/pages")  # E30 opens B (E29 no longer does: LATER 3)
    assert fetcher.queue_order(ref) == []
    fake.latency_s = 0.0
    wait(signed_in)


def test_a_missing_local_file_is_storage_unavailable(
    signed_in: TestClient, conn: Any, seed: Callable[..., Seeded]
) -> None:
    unit = seed("fake-manga").units[0]
    store = signed_in.app.state.content_store  # type: ignore[attr-defined]
    path = store.staging_dir("j") / "x.cbz"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("0001.jpg", next(IMAGES.glob("*.jpg")).read_bytes())
    data = path.read_bytes()
    staged = StagedFile(path, "cbz", len(data), hashlib.sha256(data).hexdigest(), ("0001.jpg",), 1)
    store.commit(conn, staged, unit_id=unit.id, target_rel="library/a.cbz", origin="download")
    (signed_in.app.state.config.content_dir / "library/a.cbz").unlink()  # type: ignore[attr-defined]
    r = signed_in.get(f"/api/reader/units/{unit.id}/pages/0")
    assert (r.status_code, r.json()["code"]) == (503, "STORAGE_UNAVAILABLE")


@pytest.mark.parametrize("damage", ["not_a_zip", "bad_page"])
def test_a_damaged_local_file_says_so_instead_of_failing(
    signed_in: TestClient, conn: Any, seed: Callable[..., Seeded], damage: str
) -> None:
    unit = seed("fake-manga").units[0]
    store = signed_in.app.state.content_store  # type: ignore[attr-defined]
    path = store.staging_dir("j") / "x.cbz"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("0001.jpg", next(IMAGES.glob("*.jpg")).read_bytes())
    data = path.read_bytes()
    staged = StagedFile(path, "cbz", len(data), hashlib.sha256(data).hexdigest(), ("0001.jpg",), 1)
    store.commit(conn, staged, unit_id=unit.id, target_rel="library/a.cbz", origin="download")
    broken = bytearray(b"\0" * len(data) if damage == "not_a_zip" else data)
    broken[200] ^= 0xFF  # inside the page's bytes: its checksum no longer matches
    (signed_in.app.state.config.content_dir / "library/a.cbz").write_bytes(broken)  # type: ignore[attr-defined]
    r = signed_in.get(f"/api/reader/units/{unit.id}/pages/0")
    assert (r.status_code, r.json()["code"]) == (502, "BOOK_INVALID")
