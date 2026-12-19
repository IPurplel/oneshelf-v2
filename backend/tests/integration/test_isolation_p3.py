from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from oneshelf.api.deps import SESSION_COOKIE
from tests import factories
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


def put(c: TestClient, uid: str, base: int, page: int) -> Any:
    return c.put(
        f"/api/progress/units/{uid}",
        json={
            "base_revision": base,
            "locator": {"type": "pages", "page_index": page, "page_count": 6},
            "fraction": 0.4,
            "client_id": "c",
        },
    )


def test_profiles_never_see_each_others_progress(
    signed_in: TestClient, app_client: TestClient, conn: Any, seed: Callable[..., Seeded]
) -> None:
    s = seed()
    a, b = s.unit("fm-1").id, s.unit("fm-2a").id
    assert put(signed_in, a, 0, 4).status_code == 200  # member A
    other = factories.make_profile(conn, name="Other")
    token_a = signed_in.cookies.get(SESSION_COOKIE)
    signed_in.cookies.set(SESSION_COOKIE, factories.make_session(conn, other.id))  # now profile B
    seen = signed_in.get(f"/api/progress/units/{a}").json()
    assert seen["revision"] == 0 and seen["state"] == "unread" and seen["locator"] is None
    assert signed_in.get(f"/api/progress/works/{s.work.id}").json()["units"] == {}
    assert signed_in.get("/api/progress/continue").json()["items"] == []
    assert put(signed_in, a, 0, 1).json()["revision"] == 1  # B's own first write: base 0 is fine
    assert put(signed_in, b, 0, 2).status_code == 200
    signed_in.cookies.set(SESSION_COOKIE, token_a)  # back to A
    mine = signed_in.get(f"/api/progress/units/{a}").json()
    assert mine["revision"] == 1 and mine["locator"]["page_index"] == 4
    assert signed_in.get(f"/api/progress/units/{b}").json()["revision"] == 0
    assert [i["unit"]["id"] for i in signed_in.get("/api/progress/continue").json()["items"]] == [a]


def test_a_chapter_one_profile_warmed_is_a_cache_hit_for_another(
    signed_in: TestClient, conn: Any, seed: Callable[..., Seeded], fake: Any
) -> None:
    uid = seed().unit("fm-1").id
    signed_in.get(f"/api/reader/units/{uid}/pages/0")
    other = factories.make_profile(conn, name="Other")
    signed_in.cookies.set(SESSION_COOKIE, factories.make_session(conn, other.id))
    r = signed_in.get(f"/api/reader/units/{uid}/pages/0")
    assert r.headers["x-oneshelf-cache"] == "ram"  # caches are shared content, not personal data
    assert [c[2] for c in fake.calls if c[0] == "fetch_page" and c[2] == 0] == [0]
