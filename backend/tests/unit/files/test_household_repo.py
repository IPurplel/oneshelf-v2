from __future__ import annotations

import sqlite3

from oneshelf.files import household_repo as hr
from oneshelf.settings import defaults


def test_defaults_when_nothing_is_stored(db: sqlite3.Connection) -> None:
    s = hr.get_files_settings(db)
    assert s == hr.FilesSettings()
    assert (s.backup_enabled, s.backup_time, s.keep_daily, s.keep_weekly) == (True, "04:30", 7, 4)
    assert (s.downloads_paused, s.content_min_free_gib, s.source_downloads) == (False, 20, {})
    assert s.backup_time == defaults.BACKUP_TIME_DEFAULT
    assert s.content_min_free_gib * defaults.GiB == defaults.CONTENT_MIN_FREE_BYTES_DEFAULT


def test_put_then_get_round_trip(db: sqlite3.Connection) -> None:
    s = hr.FilesSettings(
        backup_enabled=False,
        backup_time="02:15",
        keep_daily=3,
        keep_weekly=0,
        downloads_paused=True,
        content_min_free_gib=50,
        source_downloads={"noorbook": True, "mangadex": False},
    )
    hr.put_files_settings(db, s)
    assert hr.get_files_settings(db) == s
    hr.put_files_settings(db, hr.FilesSettings(keep_daily=9))  # overwrite, one row
    assert hr.get_files_settings(db).keep_daily == 9
    assert db.execute("SELECT COUNT(*) FROM household_settings").fetchone()[0] == 1


def test_unknown_and_missing_keys_in_a_stored_value_fall_back(db: sqlite3.Connection) -> None:
    db.execute(
        "INSERT INTO household_settings(key, value_json, updated_at) VALUES ('files', ?, 'now')",
        ('{"keep_daily": 5, "from_the_future": 1}',),
    )
    s = hr.get_files_settings(db)
    assert s.keep_daily == 5 and s.keep_weekly == 4


def test_source_policy_defaults() -> None:
    s = hr.FilesSettings()
    assert hr.source_download_allowed(s, "mangadex") is True
    assert hr.source_download_allowed(s, "noorbook") is False  # O-16
    assert hr.source_download_allowed(s, "local") is False
    assert hr.source_download_allowed(s, "no-such-source") is False


def test_owner_override_switches_a_source_either_way() -> None:
    s = hr.FilesSettings(source_downloads={"noorbook": True, "mangadex": False})
    assert hr.source_download_allowed(s, "noorbook") is True
    assert hr.source_download_allowed(s, "mangadex") is False


def test_webtoon_and_tapas_override_true_is_still_not_allowed() -> None:
    s = hr.FilesSettings(source_downloads={"webtoon": True, "tapas": True})
    assert hr.source_download_allowed(s, "webtoon") is False
    assert hr.source_download_allowed(s, "tapas") is False
