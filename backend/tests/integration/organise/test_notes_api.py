"""E88 notes (P5-2)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from tests.integration.organise.conftest import Library


def test_no_note_reads_empty(library: Library, as_alice: Callable[[], TestClient]) -> None:
    r = as_alice().get(f"/api/works/{library.work.id}/note")
    assert r.status_code == 200
    assert r.json() == {"work_id": library.work.id, "text": "", "revision": 0, "updated_at": None}


def test_note_cas_conflict_is_409(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    url = f"/api/works/{library.work.id}/note"
    r = c.put(url, json={"text": "line1\n\n  line2  ", "base_revision": 0})
    assert r.status_code == 200 and r.json()["revision"] == 1
    assert r.json()["text"] == "line1\n\n  line2  "  # never trimmed inside
    stale = c.put(url, json={"text": "other", "base_revision": 0})
    assert stale.status_code == 409 and stale.json()["code"] == "EDIT_CONFLICT"
    ok = c.put(url, json={"text": "v2", "base_revision": 1})
    assert ok.status_code == 200 and ok.json()["revision"] == 2
    assert c.put(url, json={"text": "v3", "base_revision": 1}).status_code == 409
    assert c.get(url).json()["text"] == "v2"


def test_note_text_is_nfc(library: Library, as_alice: Callable[[], TestClient]) -> None:
    r = as_alice().put(f"/api/works/{library.work.id}/note", json={"text": "e\u0301", "base_revision": 0})
    assert r.json()["text"] == "\u00e9"


def test_note_blank_deletes(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    url = f"/api/works/{library.work.id}/note"
    c.put(url, json={"text": "hello", "base_revision": 0})
    r = c.put(url, json={"text": " \n ", "base_revision": 1})
    assert r.status_code == 200
    assert r.json() == {"work_id": library.work.id, "text": "", "revision": 0, "updated_at": None}
    assert c.get(url).json()["revision"] == 0
    # blank on a stale revision still conflicts; blank with nothing stored is a no-op
    assert c.put(url, json={"text": "", "base_revision": 0}).status_code == 200
    c.put(url, json={"text": "again", "base_revision": 0})
    assert c.put(url, json={"text": "", "base_revision": 0}).status_code == 409


def test_note_too_long_is_422(library: Library, as_alice: Callable[[], TestClient]) -> None:
    r = as_alice().put(f"/api/works/{library.work.id}/note", json={"text": "x" * 20_001, "base_revision": 0})
    assert r.status_code == 422


def test_note_of_an_invisible_work_is_404(library: Library, as_alice: Callable[[], TestClient]) -> None:
    c = as_alice()
    for w in (library.filtered.id, library.hidden.id, "nope"):
        assert c.get(f"/api/works/{w}/note").status_code == 404
        assert c.put(f"/api/works/{w}/note", json={"text": "a", "base_revision": 0}).status_code == 404


def test_two_profiles_keep_separate_notes(
    library: Library, as_alice: Callable[[], TestClient], as_bob: Callable[[], TestClient]
) -> None:
    url = f"/api/works/{library.work.id}/note"
    as_alice().put(url, json={"text": "alice", "base_revision": 0})
    b = as_bob()
    assert b.get(url).json()["text"] == ""
    assert b.put(url, json={"text": "bob", "base_revision": 0}).json()["revision"] == 1
    assert as_alice().get(url).json()["text"] == "alice"
