"""Phase-4 contracts (docs/plan/phase-4.md §4): defaults, schemas, seams and the shared read side."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from oneshelf.api import schemas
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.events.types import Event, NullPublisher
from oneshelf.follows.types import (
    NullReleaseSink,
    ProfileRelease,
    WatchRow,
    check_state,
    is_followable,
)
from oneshelf.library import catalog_trust
from oneshelf.settings import defaults
from oneshelf.sources.fake import FakeAdapter
from tests import factories

T0 = "2026-01-01T00:00:00.000Z"


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "db" / "oneshelf.db"
    migrate(path, tmp_path / "snaps")
    c = connect(path)
    yield c
    c.close()


# ---- defaults (§4.1) --------------------------------------------------------------------------------
def test_follow_defaults_are_consistent() -> None:
    assert defaults.FOLLOW_CHECK_INTERVAL_S == 12 * 3600
    assert 0 < defaults.FOLLOW_CHECK_JITTER_S < defaults.FOLLOW_CHECK_INTERVAL_S / 4
    assert defaults.FOLLOW_RETRY_BASE_S < defaults.FOLLOW_RETRY_MAX_S <= defaults.FOLLOW_CHECK_INTERVAL_S
    assert defaults.CATALOG_SUSPICIOUS_MIN_LOST == 5 and defaults.CATALOG_SUSPICIOUS_MIN_FRACTION == 0.5
    assert defaults.CATALOG_SUSPICIOUS_CONFIRM_MIN_S < defaults.FOLLOW_SUSPICIOUS_RECHECK_S
    assert (
        defaults.FOLLOW_SCHEDULER_START_DELAY_S >= 30
    )  # a short-lived test app never runs a scheduled check
    assert defaults.NOTIFICATIONS_PAGE_DEFAULT <= defaults.NOTIFICATIONS_PAGE_MAX
    assert defaults.EVENTS_HEARTBEAT_S < 60
    assert "gutenberg" in defaults.FOLLOW_EXCLUDED_SOURCES and "3asq" not in defaults.FOLLOW_EXCLUDED_SOURCES
    # ROADMAP phase 4: an incremental 3asq check reads only the first (newest-first) chapter-list page
    assert defaults.FOLLOW_FIRST_PAGE_ONLY_SOURCES == ("3asq",)


# ---- schemas (§4.3) ---------------------------------------------------------------------------------
def test_follow_write_defaults_never_download() -> None:
    """INV-9: a follow without an explicit opt-in never downloads."""
    w = schemas.FollowWrite.model_validate({})
    assert (w.notify, w.download_new) == (True, False)
    with pytest.raises(ValidationError):
        schemas.FollowWrite.model_validate({"notify": True, "auto": 1})


@pytest.mark.parametrize(
    "body",
    [{}, {"all": False}, {"ids": []}, {"ids": ["a"], "all": True}, {"work_id": "w", "ids": ["a"]}],
)
def test_notifications_read_needs_exactly_one_target(body: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        schemas.NotificationsRead.model_validate(body)


@pytest.mark.parametrize("body", [{"ids": ["a", "a", "b"]}, {"work_id": "w"}, {"all": True}])
def test_notifications_read_accepts_one_target(body: dict[str, object]) -> None:
    r = schemas.NotificationsRead.model_validate(body)
    if r.ids is not None:
        assert r.ids == ["a", "b"]  # deduplicated, order kept


def test_notifications_read_caps_ids() -> None:
    with pytest.raises(ValidationError):
        schemas.NotificationsRead.model_validate(
            {"ids": [str(i) for i in range(defaults.NOTIFICATIONS_PAGE_MAX + 1)]}
        )


def test_response_models_round_trip() -> None:
    item = schemas.FollowItem(
        track_id="t",
        work_id="w",
        work_title="عنوان",
        cover_id=None,
        source_id="3asq",
        language="ar",
        notify=True,
        download_new=False,
        download_allowed=False,
        created_at=T0,
        new_units=2,
        check_state="pending",
        last_check_at=None,
        next_check_at=None,
    )
    page = schemas.WorkFollows(
        work_id="w",
        tracks=[
            schemas.TrackFollow(
                track_id="t",
                source_id="3asq",
                language="ar",
                followable=True,
                following=item,
                new_unit_ids=["u1", "u2"],
            )
        ],
    )
    assert schemas.WorkFollows.model_validate_json(page.model_dump_json()) == page
    n = schemas.Notification(
        id="n",
        kind="release",
        work_id="w",
        work_title="T",
        cover_id=None,
        track_id="t",
        source_id="fake",
        language="en",
        unit_count=3,
        units=[schemas.NotificationUnit(unit_id="u", number="4", title=None)],
        created_at=T0,
        read=False,
    )
    p = schemas.NotificationPage(items=[n], unread=1, next_before=None)
    assert schemas.NotificationPage.model_validate_json(p.model_dump_json()) == p
    s = schemas.FollowSummary(unread=1, works=[schemas.WorkNewUnits(work_id="w", new_units=3)])
    assert s.model_dump() == {"unread": 1, "works": [{"work_id": "w", "new_units": 3}]}
    e = schemas.LiveEvent(type="notification", unread=1, work_id="w", track_id="t", notification_id="n")
    assert schemas.LiveEvent.model_validate(e.model_dump()) == e


# ---- seams (§4.2) -----------------------------------------------------------------------------------
def test_followable_sources() -> None:
    info = FakeAdapter().info
    assert is_followable(info)
    assert not is_followable(replace(info, id="gutenberg"))
    assert not is_followable(replace(info, capabilities=frozenset({"search", "work"})))


def _watch(**kw: object) -> WatchRow:
    base: dict[str, object] = {
        "track_id": "t",
        "baseline_at": T0,
        "last_check_at": T0,
        "last_full_at": None,
        "next_check_at": T0,
        "last_result": "ok",
        "last_error_code": None,
        "failures": 0,
        "updated_at": T0,
    }
    base.update(kw)
    return WatchRow(**base)  # type: ignore[arg-type]


def test_check_state_mapping() -> None:
    trusted = catalog_trust.TrustState.trusted("t")
    assert check_state(None, trusted) == "pending"
    assert check_state(_watch(last_result=None), trusted) == "pending"
    assert check_state(_watch(), trusted) == "ok"
    assert check_state(_watch(last_result="new"), trusted) == "ok"
    assert check_state(_watch(last_result="error"), trusted) == "error"
    assert check_state(_watch(), replace(trusted, state="suspicious")) == "suspicious"


def test_null_seams_do_nothing() -> None:
    sink = NullReleaseSink()
    assert sink.download_allowed("mangadex") is False
    sink.on_releases(None, [ProfileRelease("p", "t", "w", ("u",), download_new=True)])
    NullPublisher().publish("p", Event("hello", {"unread": 0}))


def test_trust_state_defaults_to_trusted_and_reads_the_row(db: sqlite3.Connection) -> None:
    work = factories.make_work(db)
    track = factories.make_track(db, work.id)
    assert catalog_trust.get_state(db, track.id) == catalog_trust.TrustState.trusted(track.id)
    db.execute(
        "INSERT INTO catalog_trust(track_id,state,reason,lost_count,known_count,suspicious_since,updated_at)"
        " VALUES (?,?,?,?,?,?,?)",
        (track.id, "suspicious", "collapse", 40, 60, T0, T0),
    )
    s = catalog_trust.get_state(db, track.id)
    assert (s.state, s.reason, s.lost_count, s.known_count, s.suspicious_since, s.rebased_at) == (
        "suspicious",
        "collapse",
        40,
        60,
        T0,
        None,
    )
