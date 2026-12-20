"""organise.visibility: the one place phase 5 asks "may this profile see this work / unit?" (plan 4.4).

A work outside the profile's content filter, or reachable only through sources the owner hid for it, does not
exist for that profile: 404, never 403 (ARCHITECTURE 4.5, O-8, P-1/P-9)."""

from __future__ import annotations

from typing import Any

import pytest

from oneshelf.core.errors import ApiError
from oneshelf.organise import visibility
from oneshelf.profiles import repo as profiles_repo
from oneshelf.profiles.models import ProfileRow
from tests import factories


def _hide(conn: Any, profile: ProfileRow, *sources: str) -> None:
    profiles_repo.put_settings(conn, profile.id, {"hidden_sources": {"source_ids": list(sources)}})


def test_visible_work_passes(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn, content_rating="safe")
    factories.make_track(conn, w.id)
    assert visibility.require_work(conn, member.id, w.id).id == w.id


def test_missing_work_is_404(conn: Any, member: ProfileRow) -> None:
    with pytest.raises(ApiError) as e:
        visibility.require_work(conn, member.id, "nope")
    assert e.value.status == 404 and e.value.code == "NOT_FOUND"


def test_rating_outside_filter_is_404(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn, content_rating="erotica")  # default filter: safe + suggestive
    factories.make_track(conn, w.id)
    with pytest.raises(ApiError) as e:
        visibility.require_work(conn, member.id, w.id)
    assert e.value.status == 404


def test_work_only_on_a_hidden_source_is_404(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn)
    factories.make_track(conn, w.id, source_id="fake")
    _hide(conn, member, "fake")
    with pytest.raises(ApiError):
        visibility.require_work(conn, member.id, w.id)


def test_work_also_on_a_visible_source_stays(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn)
    factories.make_track(conn, w.id, source_id="fake")
    factories.make_track(conn, w.id, source_id="other")
    _hide(conn, member, "fake")
    assert visibility.require_work(conn, member.id, w.id).id == w.id


def test_unit_of_a_hidden_source_is_404(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn)
    t = factories.make_track(conn, w.id, source_id="fake")
    factories.make_track(conn, w.id, source_id="other")
    (u,) = factories.make_units(conn, t.id, 1)
    _hide(conn, member, "fake")
    with pytest.raises(ApiError):
        visibility.require_unit(conn, member.id, u.id)  # the work is visible, this unit's source is not


def test_require_unit_answers_unit_and_work(conn: Any, member: ProfileRow) -> None:
    w = factories.make_work(conn)
    t = factories.make_track(conn, w.id)
    (u,) = factories.make_units(conn, t.id, 1)
    unit, work_id = visibility.require_unit(conn, member.id, u.id)
    assert (unit.id, work_id) == (u.id, w.id)
    with pytest.raises(ApiError):
        visibility.require_unit(conn, member.id, "nope")


def test_sql_fragment_filters_lists(conn: Any, member: ProfileRow) -> None:
    ok = factories.make_work(conn, content_rating="safe")
    factories.make_track(conn, ok.id)
    bad = factories.make_work(conn, content_rating="pornographic")
    factories.make_track(conn, bad.id)
    hidden = factories.make_work(conn)
    factories.make_track(conn, hidden.id, source_id="hiddensrc")
    _hide(conn, member, "hiddensrc")
    vis = visibility.for_profile(conn, member.id)
    cond, args = vis.sql("w")
    rows = conn.execute(f"SELECT w.id FROM works w WHERE {cond}", args).fetchall()  # noqa: S608
    assert {r["id"] for r in rows} == {ok.id}
    assert vis.allows(conn, ok.id) and not vis.allows(conn, bad.id) and not vis.allows(conn, hidden.id)
