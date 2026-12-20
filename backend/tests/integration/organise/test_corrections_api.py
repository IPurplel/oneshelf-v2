"""E96 GET/PUT/DELETE /works/{id}/correction (P5-5)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from tests.integration.organise.conftest import Library


def _url(work_id: str) -> str:
    return f"/api/works/{work_id}/correction"


def test_get_without_a_correction_answers_source_values(
    library: Library, as_alice: Callable[[], TestClient]
) -> None:
    r = as_alice().get(_url(library.work.id))
    assert r.status_code == 200
    body = r.json()
    assert body["title"] is None and body["content_type"] is None and body["reading_direction"] is None
    assert body["updated_at"] is None
    assert body["source_title"] == library.work.title
    assert body["source_content_type"] == "manga"


def test_put_get_delete_round_trip(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    r = c.put(_url(library.work.id), json={"title": "  عنوان مصحح  ", "reading_direction": "ltr"})
    assert r.status_code == 200
    assert r.json()["title"] == "عنوان مصحح"
    assert r.json()["reading_direction"] == "ltr"
    assert r.json()["updated_at"] is not None
    assert r.json()["source_title"] == library.work.title
    assert c.get(_url(library.work.id)).json()["title"] == "عنوان مصحح"
    assert c.delete(_url(library.work.id)).status_code == 204
    assert c.get(_url(library.work.id)).json()["title"] is None
    assert c.delete(_url(library.work.id)).status_code == 204  # idempotent


def test_put_replaces_the_whole_correction(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    c.put(_url(library.work.id), json={"title": "A", "content_type": "comic"})
    r = c.put(_url(library.work.id), json={"reading_direction": "rtl"})
    assert r.json()["title"] is None and r.json()["content_type"] is None
    assert r.json()["reading_direction"] == "rtl"


def test_put_needs_a_field(library: Library, as_alice: Callable[[], TestClient]) -> None:
    assert as_alice().put(_url(library.work.id), json={}).status_code == 422


def test_correction_of_an_invisible_work_is_404(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    for w in (library.filtered, library.hidden):
        assert c.get(_url(w.id)).status_code == 404
        assert c.put(_url(w.id), json={"title": "x"}).status_code == 404
        assert c.delete(_url(w.id)).status_code == 404
    assert c.get(_url("no-such-work")).status_code == 404


def test_correction_is_per_profile(
    library: Library, as_alice: Callable[[], TestClient], as_bob: Callable[[], TestClient]
) -> None:
    c = as_alice()
    c.put(_url(library.work.id), json={"title": "Alice's title"})
    assert c.get(f"/api/works/{library.work.id}").json()["title"] == "Alice's title"
    c = as_bob()
    assert c.get(_url(library.work.id)).json()["title"] is None
    assert c.get(f"/api/works/{library.work.id}").json()["title"] == library.work.title
    c.put(_url(library.work.id), json={"title": "Bob's title"})
    assert as_alice().get(f"/api/works/{library.work.id}").json()["title"] == "Alice's title"
    as_bob().delete(_url(library.work.id))
    assert as_alice().get(_url(library.work.id)).json()["title"] == "Alice's title"
