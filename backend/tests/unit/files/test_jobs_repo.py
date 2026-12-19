from __future__ import annotations

import sqlite3

from oneshelf.core import clock
from oneshelf.files import jobs_repo
from tests import factories


def _profile(db: sqlite3.Connection, **kw: object) -> str:
    return factories.make_profile(db, **kw).id  # type: ignore[arg-type]


def test_second_active_download_of_a_unit_returns_none(db: sqlite3.Connection, unit_ids: list[str]) -> None:
    p = _profile(db)
    first = jobs_repo.insert_download(db, unit_ids[0], p)
    assert first is not None and first.state == "queued" and first.kind == "download"
    assert jobs_repo.insert_download(db, unit_ids[0], p) is None
    jobs_repo.transition(db, first.id, "waiting", wait_reason="backoff")
    assert jobs_repo.insert_download(db, unit_ids[0], p) is None  # waiting is still active
    jobs_repo.transition(db, first.id, "done")
    again = jobs_repo.insert_download(db, unit_ids[0], p)
    assert again is not None and again.id != first.id


def test_insert_import_keeps_its_metadata(db: sqlite3.Connection) -> None:
    owner = _profile(db, is_owner=True)
    job = jobs_repo.insert_import(db, owner, {"name": "a.cbz", "type": "cbz", "direction": "rtl"})
    assert job.kind == "import" and job.unit_id is None and job.state == "queued"
    assert job.import_meta == {"name": "a.cbz", "type": "cbz", "direction": "rtl"}
    assert jobs_repo.get(db, job.id) == job
    assert jobs_repo.get(db, "nope") is None


def test_transition_is_one_write_statement(db: sqlite3.Connection, unit_ids: list[str]) -> None:
    job = jobs_repo.insert_download(db, unit_ids[0], _profile(db))
    assert job is not None
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    try:
        out = jobs_repo.transition(
            db, job.id, "waiting", wait_reason="backoff", attempts=1, next_attempt_at="x"
        )
    finally:
        db.set_trace_callback(None)
    writes = [s for s in seen if s.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE", "BEGIN"))]
    assert len(writes) == 1 and writes[0].lstrip().upper().startswith("UPDATE")
    assert (out.state, out.wait_reason, out.attempts, out.next_attempt_at) == ("waiting", "backoff", 1, "x")


def test_leaving_waiting_clears_the_wait_fields(db: sqlite3.Connection, unit_ids: list[str]) -> None:
    job = jobs_repo.insert_download(db, unit_ids[0], _profile(db))
    assert job is not None
    jobs_repo.transition(db, job.id, "waiting", wait_reason="backoff", next_attempt_at="2030-01-01")
    out = jobs_repo.transition(db, job.id, "failed", error_code="NOT_FOUND")
    assert out.wait_reason is None and out.next_attempt_at is None and out.error_code == "NOT_FOUND"
    assert out.attempts == 0


def test_list_for_scopes_and_member_isolation(db: sqlite3.Connection, unit_ids: list[str]) -> None:
    a, b = _profile(db), _profile(db)
    ja = jobs_repo.insert_download(db, unit_ids[0], a)
    jb = jobs_repo.insert_download(db, unit_ids[1], b)
    jc = jobs_repo.insert_download(db, unit_ids[2], a)
    assert ja and jb and jc
    jobs_repo.transition(db, jc.id, "done")
    assert [j.id for j in jobs_repo.list_for(db, a, "active")] == [ja.id]
    assert [j.id for j in jobs_repo.list_for(db, a, "finished")] == [jc.id]
    assert [j.id for j in jobs_repo.list_for(db, b, "active")] == [jb.id]
    assert jobs_repo.list_for(db, b, "finished") == []
    assert {j.id for j in jobs_repo.list_for(db, None, "active")} == {ja.id, jb.id}  # owner view


def test_requeue_running_turns_running_into_queued(db: sqlite3.Connection, unit_ids: list[str]) -> None:
    p = _profile(db)
    j1 = jobs_repo.insert_download(db, unit_ids[0], p)
    j2 = jobs_repo.insert_download(db, unit_ids[1], p)
    assert j1 and j2
    jobs_repo.transition(db, j1.id, "running")
    assert jobs_repo.requeue_running(db) == 1
    got = jobs_repo.get(db, j1.id)
    assert got is not None and got.state == "queued"
    other = jobs_repo.get(db, j2.id)
    assert other is not None and other.state == "queued"


def test_next_runnable_is_fifo_and_honours_next_attempt(db: sqlite3.Connection, unit_ids: list[str]) -> None:
    p = _profile(db)
    j1 = jobs_repo.insert_download(db, unit_ids[0], p)
    j2 = jobs_repo.insert_download(db, unit_ids[1], p)
    j3 = jobs_repo.insert_download(db, unit_ids[2], p)
    assert j1 and j2 and j3
    jobs_repo.transition(
        db, j1.id, "waiting", wait_reason="backoff", next_attempt_at="2030-01-01T00:00:00.000Z"
    )
    jobs_repo.transition(db, j3.id, "running")
    now = "2026-01-01T00:00:00.000Z"
    assert [j.id for j in jobs_repo.next_runnable(db, "download", now)] == [j2.id]
    later = "2031-01-01T00:00:00.000Z"
    assert [j.id for j in jobs_repo.next_runnable(db, "download", later)] == [j1.id, j2.id]
    assert jobs_repo.next_runnable(db, "import", later) == []


def test_prune_finished_removes_only_old_done_and_cancelled(
    db: sqlite3.Connection, unit_ids: list[str]
) -> None:
    p = _profile(db)
    jobs = [jobs_repo.insert_download(db, u, p) for u in unit_ids]
    assert all(jobs)
    done, cancelled, failed = (j for j in jobs if j)
    jobs_repo.transition(db, done.id, "done")
    jobs_repo.transition(db, cancelled.id, "cancelled")
    jobs_repo.transition(db, failed.id, "failed", error_code="X")
    assert jobs_repo.prune_finished(db, "2000-01-01T00:00:00.000Z") == 0  # nothing that old
    assert jobs_repo.prune_finished(db, clock.to_iso(clock.now().replace(year=2100))) == 2
    assert jobs_repo.get(db, failed.id) is not None
    assert jobs_repo.get(db, done.id) is None


def test_requeue_running_leaves_import_jobs_to_the_importer(db: sqlite3.Connection) -> None:
    owner = _profile(db, is_owner=True)
    job = jobs_repo.insert_import(db, owner, {"name": "a.cbz", "type": "cbz", "size": 4})
    jobs_repo.transition(db, job.id, "running")  # a half-received upload
    assert jobs_repo.requeue_running(db) == 0
    after = jobs_repo.get(db, job.id)
    assert after is not None and after.state == "running"
    assert [j.id for j in jobs_repo.list_running(db, "import")] == [job.id]


def test_error_reason_is_kept_in_the_import_meta(db: sqlite3.Connection) -> None:
    job = jobs_repo.insert_import(db, None, {"name": "a.cbz", "type": "cbz", "size": 1})
    out = jobs_repo.transition(db, job.id, "failed", error_code="IMPORT_INVALID", error_reason="no_images")
    assert out.error_reason == "no_images" and out.import_meta["name"] == "a.cbz"
    again = jobs_repo.transition(db, job.id, "queued")  # a later transition without a reason keeps it
    assert again.error_reason == "no_images"
