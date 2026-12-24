"""Owner rule (2026-12-24): no Quran sites and no sites that are wholly or mostly religious. Sources already
live that fail it are switched off once, reversibly: the owner can switch them back on, and nothing a profile
saved is touched."""

from __future__ import annotations

from pathlib import Path

import pytest

from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.settings import defaults
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry


@pytest.fixture
def conn(tmp_path: Path):  # type: ignore[no-untyped-def]
    db = tmp_path / "r.db"
    migrate(db, tmp_path / "snap")
    c = connect(db)
    yield c
    c.close()


def test_the_rule_names_the_religious_only_sources() -> None:
    assert defaults.SOURCES_OFF_BY_POLICY == ("islamhouse", "openhadith")


def test_a_source_off_by_policy_is_switched_off_once_and_the_owner_can_switch_it_back(
    conn, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    reg = SimpleRegistry([FakeAdapter()])
    reg.sync_from_db(conn)  # live before the rule: enabled
    assert reg.is_enabled("fake")
    monkeypatch.setattr(defaults, "SOURCES_OFF_BY_POLICY", ("fake",))
    after = SimpleRegistry([FakeAdapter()])
    after.sync_from_db(conn)
    assert not after.is_enabled("fake")
    assert after.settings("fake") == {}  # the marker is not a setting
    after.apply(conn, "fake", enabled=True, settings={})  # the owner's choice
    again = SimpleRegistry([FakeAdapter()])
    again.sync_from_db(conn)
    assert again.is_enabled("fake")  # not switched off a second time
    for r in (reg, after, again):
        r.close()


def test_a_new_install_starts_with_it_off(conn, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(defaults, "SOURCES_OFF_BY_POLICY", ("fake",))
    reg = SimpleRegistry([FakeAdapter()])
    reg.sync_from_db(conn)
    assert not reg.is_enabled("fake")
    reg.close()
