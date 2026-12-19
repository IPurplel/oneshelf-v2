from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from oneshelf.core import clock
from oneshelf.progress import service as progress
from oneshelf.api.schemas import PagesLocator, ProgressWrite
from tests.integration._reader_support import (  # noqa: F401
    Seeded,
    app_client,
    conn,
    fake,
    member,
    pdf_renderer,
    seed,
    signed_in,
)


def seed_progress(conn: Any, profile_id: str, unit_id: str) -> None:
    progress.write(
        conn,
        profile_id,
        unit_id,
        ProgressWrite(
            base_revision=0,
            locator=PagesLocator(type="pages", page_index=0, page_count=3),
            fraction=0.3,
            client_id="c",
        ),
    )


def set_filter(conn: Any, profile_id: str, ratings: list[str]) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (profile_id, "content_filter", json.dumps({"mangadex": ratings}), clock.now_iso()),
    )


def test_filtered_work_is_hidden_from_continue_and_the_reader_but_progress_survives(
    signed_in: TestClient, conn: Any, member: Any, seed: Callable[..., Seeded]
) -> None:
    ecchi = seed("fake-ecchi")
    safe = seed("fake-manga")
    book = seed("fake-book")  # unrated: always visible
    seed_progress(conn, member.id, ecchi.units[0].id)
    seed_progress(conn, member.id, safe.unit("fm-1").id)
    seed_progress(conn, member.id, book.units[0].id)

    def work_ids() -> set[str]:
        return {i["work"]["id"] for i in signed_in.get("/api/progress/continue").json()["items"]}

    assert work_ids() == {safe.work.id, book.work.id}  # default filter: erotica hidden
    for path in ("", "/pages", "/pages/0"):
        r = signed_in.get(f"/api/reader/units/{ecchi.units[0].id}{path}")
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND", path
    set_filter(conn, member.id, ["safe", "suggestive", "erotica"])
    signed_in.app.state.fetcher.unit_memo.clear()  # type: ignore[attr-defined]
    assert work_ids() == {ecchi.work.id, safe.work.id, book.work.id}  # shown again: nothing was deleted
    assert signed_in.get(f"/api/reader/units/{ecchi.units[0].id}").status_code == 200
    assert conn.execute("SELECT count(*) FROM reading_state").fetchone()[0] == 3
    set_filter(conn, member.id, ["safe"])
    assert work_ids() == {safe.work.id, book.work.id}
    assert conn.execute("SELECT count(*) FROM reading_state").fetchone()[0] == 3
