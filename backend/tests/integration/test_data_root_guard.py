"""The data-root guard (plan 4.3 "Roots"): while it blocks, first-run setup is refused, so a fresh empty library is
never created next to another install's content disk (review A M1, S6)."""

from __future__ import annotations

from pathlib import Path

from oneshelf.config import Config
from oneshelf.db.connection import connect
from tests import factories
from tests.integration.test_phase3_seams import _start


def _setup_body() -> dict[str, str]:
    return {
        "name": "Owner",
        "avatar": "a",
        "color": "forest",
        "ui_language": "en",
        "pin": factories.random_pin(),
    }


def test_setup_is_refused_while_the_data_root_guard_blocks(tmp_path: Path) -> None:
    old = Config(data_dir=tmp_path / "old", content_dir_override=tmp_path / "disk" / "content")
    with _start(old) as c:
        c.app.state.storage_roots.ensure_marker("content")
    fresh = Config(data_dir=tmp_path / "new", content_dir_override=old.content_dir)
    with _start(fresh) as c:
        assert c.get("/api/ready").status_code == 503
        assert c.get("/api/session").json()["setup_required"] is True  # the SPA can still show the error
        r = c.post("/api/setup", json=_setup_body())
        assert r.status_code == 503, r.text
        assert r.json()["code"] == "STORAGE_UNAVAILABLE" and r.json()["reason"] == "data_root"
    conn = connect(fresh.db_path)
    assert conn.execute("SELECT count(*) FROM profiles").fetchone()[0] == 0
    conn.close()
    with _start(fresh) as c:  # a second start is still blocked
        assert c.app.state.storage_roots.blocked_reason is not None
        assert c.get("/api/ready").status_code == 503


def test_setup_works_when_nothing_blocks(tmp_path: Path) -> None:
    with _start(Config(data_dir=tmp_path / "d", content_dir_override=tmp_path / "c")) as c:
        assert c.post("/api/setup", json=_setup_body()).status_code == 201
