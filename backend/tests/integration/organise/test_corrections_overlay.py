"""Corrections overlay the phase-1 responses (E13, E23, E29, E39) and survive a refresh (INV-4). P5-5."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.library import catalog_read, catalog_write
from oneshelf.sources.base import WorkMeta
from tests.integration.organise.conftest import Library


def _correct(c: TestClient, work_id: str, **body: Any) -> None:
    assert c.put(f"/api/works/{work_id}/correction", json=body).status_code == 200


def _set_track_direction(conn: Any, work_id: str, direction: str) -> None:
    conn.execute("UPDATE tracks SET reading_direction = ? WHERE work_id = ?", (direction, work_id))
    conn.commit()


def test_refresh_never_overwrites_a_correction(
    conn: Any, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    w = library.work
    u = library.units[0]
    assert c.put(f"/api/shelf/{w.id}").status_code == 201
    c.put(f"/api/progress/units/{u.id}", json={"state": "reading", "fraction": 0.2, "locator": None})
    _correct(c, w.id, title="Corrected")

    def titles() -> dict[str, str]:
        return {
            "work": c.get(f"/api/works/{w.id}").json()["title"],
            "shelf": c.get("/api/shelf").json()["items"][0]["work"]["title"],
            "reader": c.get(f"/api/reader/units/{u.id}").json()["work"]["title"],
            "continue": next(
                (i["work"]["title"] for i in c.get("/api/progress/continue").json()["items"]), "(none)"
            ),
        }

    before = titles()
    assert set(before.values()) <= {"Corrected", "(none)"}, before
    # a source refresh renames the work (as catalog.resolve / refresh does)
    meta = WorkMeta(source_key="k", title="Renamed By Source", content_type="manga")  # type: ignore[call-arg]
    catalog_write.update_work_from_meta(conn, w.id, meta)
    conn.commit()
    assert titles() == before
    assert c.delete(f"/api/works/{w.id}/correction").status_code == 204
    after = titles()
    assert after["work"] == "Renamed By Source"
    assert after["shelf"] == "Renamed By Source"
    assert after["reader"] == "Renamed By Source"


def test_corrected_direction_reaches_the_reader(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    uid = library.units[0].id
    assert c.get(f"/api/reader/units/{uid}").json()["reading_direction"] == "rtl"
    _correct(c, library.work.id, reading_direction="ltr")
    ctx = c.get(f"/api/reader/units/{uid}").json()
    assert ctx["reading_direction"] == "ltr"
    assert ctx["track"]["reading_direction"] == "ltr"
    assert c.get(f"/api/works/{library.work.id}").json()["tracks"][0]["reading_direction"] == "ltr"


def test_corrected_type_reresolves_auto_direction(
    conn: Any, library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    uid = library.units[0].id
    _correct(c, library.work.id, content_type="comic")  # manga -> comic: auto resolves ltr
    ctx = c.get(f"/api/reader/units/{uid}").json()
    assert ctx["reading_direction"] == "ltr"
    assert ctx["work"]["content_type"] == "comic"
    detail = c.get(f"/api/works/{library.work.id}").json()
    assert detail["content_type"] == "comic"
    assert detail["tracks"][0]["reading_direction"] == "ltr"
    # a direction the source set explicitly is kept
    _set_track_direction(conn, library.work.id, "rtl")
    assert c.get(f"/api/reader/units/{uid}").json()["reading_direction"] == "rtl"
    assert c.get(f"/api/works/{library.work.id}").json()["tracks"][0]["reading_direction"] == "rtl"


def test_shelf_filter_and_sort_use_the_corrected_title(
    library: Library, as_alice: Callable[[], TestClient]
) -> None:
    c = as_alice()
    c.put(f"/api/shelf/{library.work.id}")
    c.put(f"/api/shelf/{library.other.id}")  # "Second Work"
    _correct(c, library.work.id, title="Aaa Corrected")
    items = c.get("/api/shelf", params={"sort": "title"}).json()["items"]
    assert [i["work"]["title"] for i in items] == ["Aaa Corrected", "Second Work"]
    _correct(c, library.work.id, title="Zzz Corrected")
    items = c.get("/api/shelf", params={"sort": "title"}).json()["items"]
    assert [i["work"]["title"] for i in items] == ["Second Work", "Zzz Corrected"]
    found = c.get("/api/shelf", params={"q": "zzz"}).json()["items"]
    assert [i["work"]["title"] for i in found] == ["Zzz Corrected"]
    assert c.get("/api/shelf", params={"q": "Second"}).json()["items"][0]["work"]["id"] == library.other.id


def test_reader_context_with_a_correction_runs_no_extra_query(
    library: Library, as_alice: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    c = as_alice()
    uid = library.units[0].id
    calls: list[str] = []
    real_get_track = catalog_read.get_track

    def counting(conn: Any, track_id: str) -> Any:
        calls.append(track_id)
        return real_get_track(conn, track_id)

    monkeypatch.setattr(catalog_read, "get_track", counting)
    c.get(f"/api/reader/units/{uid}")
    baseline = len(calls)
    _correct(c, library.work.id, title="T", reading_direction="ltr")
    c.get(f"/api/reader/units/{uid}")  # loads the memo
    calls.clear()
    c.get(f"/api/reader/units/{uid}")
    assert len(calls) == baseline


def test_corrections_memo_is_loaded_once(
    library: Library, as_alice: Callable[[], TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    from oneshelf.organise import corrections_repo

    c = as_alice()
    _correct(c, library.work.id, title="T")
    n = 0
    real = corrections_repo.list_for_profile

    def counting(conn: Any, pid: str) -> Any:
        nonlocal n
        n += 1
        return real(conn, pid)

    monkeypatch.setattr(corrections_repo, "list_for_profile", counting)
    for _ in range(3):
        c.get(f"/api/works/{library.work.id}")
        c.get(f"/api/reader/units/{library.units[0].id}")
    assert n == 1


def test_search_listings_are_not_overlaid(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    _correct(c, library.work.id, title="Corrected Search Title")
    r = c.get("/api/sources/fake/search", params={"q": library.work.title})
    if r.status_code == 200:
        assert "Corrected Search Title" not in r.text
