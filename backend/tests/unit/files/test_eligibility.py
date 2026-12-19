"""May this profile download this unit? (plan 0.1, O-16, P3-2 item 1)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from oneshelf.core import clock
from oneshelf.files import eligibility
from oneshelf.files.household_repo import FilesSettings, get_files_settings
from oneshelf.files.types import LocalFile
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.unit.files._dl_rig import Rig, make_rig


@pytest.fixture
def rig(tmp_path: Path, db: sqlite3.Connection) -> Iterator[Rig]:
    yield from make_rig(tmp_path, db)


def _registry_as(source_id: str) -> SimpleRegistry:
    """A registry whose FakeAdapter answers under ``source_id`` (real adapters need per-source budget caps)."""
    adapter = FakeAdapter()
    reg = SimpleRegistry([adapter])
    adapter.info = adapter.info.__class__(**{**adapter.info.__dict__, "id": source_id})
    reg._adapters = {source_id: adapter}  # noqa: SLF001
    reg._enabled = {source_id: True}  # noqa: SLF001
    reg._settings = {source_id: {}}  # noqa: SLF001
    return reg


def _check(rig: Rig, unit_id: str, profile_id: str | None = None, **kw: object) -> str:
    return eligibility.check(
        rig.db,
        rig.registry,
        rig.index,
        get_files_settings(rig.db),
        profile_id or rig.profile.id,
        unit_id,
        caches=rig.caches,
        **kw,  # type: ignore[arg-type]
    )


def test_a_readable_unit_is_ok(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    assert _check(rig, units[0].id) == "ok"


def test_an_unknown_unit_is_not_readable(rig: Rig) -> None:
    assert _check(rig, "no-such-unit") == "not_readable"


def test_an_external_unit_is_not_readable(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    assert _check(rig, units[3].id) == "not_readable"  # fm-3 is external


def test_a_local_unit_is_already_local(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    rig.index.put(LocalFile(units[0].id, "library/x.cbz", "cbz", 1, "0" * 64, (), None, "download", "t"))
    assert _check(rig, units[0].id) == "already_local"


def test_a_unit_with_an_active_job_is_queued(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    rig.job_for(units[0].id)
    assert _check(rig, units[0].id) == "queued"
    assert (
        _check(rig, units[0].id, ignore_job=rig.db.execute("SELECT id FROM file_jobs").fetchone()[0]) == "ok"
    )


def test_a_source_the_owner_turned_off_is_source_policy(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    rig.settings(source_downloads={"fake": False})
    assert _check(rig, units[0].id) == "source_policy"


def test_noor_book_is_off_by_default_and_on_when_the_owner_says_so(rig: Rig) -> None:
    reg = _registry_as("noorbook")
    work = factories.make_work(rig.db, content_type="book")
    track = factories.make_track(rig.db, work.id, source_id="noorbook", source_key="fake-book")
    unit = factories.make_units(rig.db, track.id, 1, keys=["fb-1"])[0]
    args = (rig.db, reg, rig.index, get_files_settings(rig.db), rig.profile.id, unit.id)
    assert eligibility.check(*args, caches=rig.caches) == "source_policy"
    rig.settings(source_downloads={"noorbook": True})
    args = (rig.db, reg, rig.index, get_files_settings(rig.db), rig.profile.id, unit.id)
    assert eligibility.check(*args, caches=rig.caches) == "ok"


@pytest.mark.parametrize("source_id", ["webtoon", "tapas"])
def test_webtoon_and_tapas_are_never_downloadable_even_with_an_override(rig: Rig, source_id: str) -> None:
    reg = _registry_as(source_id)
    work = factories.make_work(rig.db)
    track = factories.make_track(rig.db, work.id, source_id=source_id, source_key="fake-manga")
    unit = factories.make_units(rig.db, track.id, 1, keys=["fm-1"])[0]
    settings = FilesSettings(source_downloads={source_id: True})
    got = eligibility.check(rig.db, reg, rig.index, settings, rig.profile.id, unit.id, caches=rig.caches)
    assert got == "source_policy"


def test_a_source_hidden_for_the_requester_is_not_readable(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    rig.db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (rig.profile.id, "hidden_sources", json.dumps({"source_ids": ["fake"]}), clock.now_iso()),
    )
    assert _check(rig, units[0].id) == "not_readable"
    other = factories.make_profile(rig.db, name="Other")
    assert _check(rig, units[0].id, other.id) == "ok"


def test_a_work_the_content_filter_hides_is_not_readable(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-ecchi")  # rating 'erotica'
    assert _check(rig, units[0].id) == "not_readable"  # the default filter hides it
    rig.db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (rig.profile.id, "content_filter", json.dumps({"mangadex": ["safe", "erotica"]}), clock.now_iso()),
    )
    assert _check(rig, units[0].id) == "ok"  # the owner allowed it for this profile


def test_a_book_unit_is_ok(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-book")
    assert _check(rig, units[0].id) == "ok"


def test_no_profile_means_no_filter_but_the_same_policy(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    settings = get_files_settings(rig.db)
    got = eligibility.check(rig.db, rig.registry, rig.index, settings, None, units[0].id, caches=rig.caches)
    assert got == "ok"


def test_the_signature_matches_the_contract_without_caches(rig: Rig) -> None:
    _, _, units = factories.seed_fake(rig.db, "fake-manga")
    settings = get_files_settings(rig.db)
    assert eligibility.check(rig.db, rig.registry, rig.index, settings, rig.profile.id, units[0].id) == "ok"
