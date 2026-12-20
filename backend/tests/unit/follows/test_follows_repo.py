"""follows_repo (P4-0 contract, then P4-2): per-profile follows with a soft unfollow for undo."""

from __future__ import annotations

import sqlite3

from oneshelf.follows import follows_repo
from tests import factories

T0 = "2026-01-01T00:00:00.000Z"
T1 = "2026-01-01T00:05:00.000Z"
T2 = "2026-01-01T00:20:00.000Z"


def _setup(db: sqlite3.Connection) -> tuple[str, str, str, str]:
    a = factories.make_profile(db, name="A")
    b = factories.make_profile(db, name="B")
    work = factories.make_work(db)
    track = factories.make_track(db, work.id)
    return a.id, b.id, work.id, track.id


def test_upsert_creates_with_defaults_off_for_downloads(db: sqlite3.Connection) -> None:
    a, _, work, track = _setup(db)
    row = follows_repo.upsert(db, a, track, work, notify=True, download_new=False, now=T0)
    assert (row.notify, row.download_new, row.removed_at, row.created_at) == (True, False, None, T0)
    assert follows_repo.get(db, a, track) == row


def test_upsert_on_an_active_follow_changes_settings_and_keeps_created_at(db: sqlite3.Connection) -> None:
    a, _, work, track = _setup(db)
    follows_repo.upsert(db, a, track, work, notify=True, download_new=False, now=T0)
    row = follows_repo.upsert(db, a, track, work, notify=False, download_new=True, now=T1)
    assert (row.notify, row.download_new, row.created_at, row.updated_at) == (False, True, T0, T1)


def test_remove_then_restore_keeps_the_original_follow(db: sqlite3.Connection) -> None:
    a, _, work, track = _setup(db)
    follows_repo.upsert(db, a, track, work, notify=False, download_new=False, now=T0)
    assert follows_repo.remove(db, a, track, now=T1) is True
    assert follows_repo.list_active(db, a) == []
    assert follows_repo.active_followers(db, track) == []
    assert follows_repo.restore(db, a, track, removed_after=T0) is True
    row = follows_repo.get(db, a, track)
    assert row is not None and (row.removed_at, row.created_at, row.notify) == (None, T0, False)


def test_restore_after_the_window_does_nothing(db: sqlite3.Connection) -> None:
    a, _, work, track = _setup(db)
    follows_repo.upsert(db, a, track, work, notify=True, download_new=False, now=T0)
    follows_repo.remove(db, a, track, now=T1)
    assert follows_repo.restore(db, a, track, removed_after=T2) is False
    assert follows_repo.list_active(db, a) == []


def test_following_again_after_a_removal_is_a_new_follow(db: sqlite3.Connection) -> None:
    a, _, work, track = _setup(db)
    follows_repo.upsert(db, a, track, work, notify=True, download_new=False, now=T0)
    follows_repo.remove(db, a, track, now=T1)
    row = follows_repo.upsert(db, a, track, work, notify=True, download_new=False, now=T2)
    assert (row.created_at, row.removed_at) == (T2, None)


def test_profiles_never_see_each_others_follows(db: sqlite3.Connection) -> None:
    a, b, work, track = _setup(db)
    follows_repo.upsert(db, a, track, work, notify=True, download_new=False, now=T0)
    assert follows_repo.get(db, b, track) is None
    assert follows_repo.list_active(db, b) == []
    assert follows_repo.for_work(db, b, work) == []
    assert [r.profile_id for r in follows_repo.active_followers(db, track)] == [a]
    assert follows_repo.count_active(db, a) == 1 and follows_repo.count_active(db, b) == 0


def test_purge_removed_deletes_only_expired_unfollows(db: sqlite3.Connection) -> None:
    a, b, work, track = _setup(db)
    follows_repo.upsert(db, a, track, work, notify=True, download_new=False, now=T0)
    follows_repo.upsert(db, b, track, work, notify=True, download_new=False, now=T0)
    follows_repo.remove(db, a, track, now=T1)
    assert follows_repo.purge_removed(db, removed_before=T2) == 1
    assert follows_repo.get(db, a, track) is None
    assert follows_repo.get(db, b, track) is not None
