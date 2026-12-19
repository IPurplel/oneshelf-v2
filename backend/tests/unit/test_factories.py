from typing import Any

from oneshelf.sources.fake import FakeAdapter
from tests import factories


def test_make_units_accepts_explicit_keys_numbers_and_groups(conn: Any) -> None:
    track = factories.make_track(conn, factories.make_work(conn).id)
    units = factories.make_units(
        conn,
        track.id,
        2,
        keys=["k-a", "k-b"],
        numbers=["1", None],
        groups_per_unit=[("G1",), ("G1", "G2")],
    )
    assert [u.source_key for u in units] == ["k-a", "k-b"]
    assert [u.number for u in units] == ["1", None]
    assert [u.groups for u in units] == [("G1",), ("G1", "G2")]
    assert [u.source_order for u in units] == [0.0, 1.0]


def test_make_units_defaults_unchanged(conn: Any) -> None:
    track = factories.make_track(conn, factories.make_work(conn).id)
    units = factories.make_units(conn, track.id, 2, groups=("G",))
    assert [u.number for u in units] == ["1", "2"] and all(u.groups == ("G",) for u in units)


def test_seed_fake_mirrors_the_fake_adapter_catalogue(conn: Any) -> None:
    work, track, units = factories.seed_fake(conn)
    adapter = FakeAdapter()
    listing = adapter.get_work("fake-manga")
    assert work.title == listing.title and work.content_rating == listing.content_rating
    assert work.content_type == listing.content_type
    assert track.source_id == "fake" and track.source_key == "fake-manga" and track.language == "en"
    assert track.cover_url == listing.cover_url and track.source_url == listing.source_url
    assert [u.source_key for u in units] == ["fm-1", "fm-2a", "fm-2b", "fm-3", "fm-4"]
    assert [u.groups for u in units] == [("Group A",), ("Group A",), ("Group B",), (), ("Group A",)]
    ext = units[3]
    assert ext.availability == "external" and ext.external_url == "https://publisher.test/fake-manga/3"
    assert [u.page_count for u in units] == [6, 6, 6, None, 6]
    assert [u.number for u in units] == ["1", "2", "2", "3", "4"]


def test_seed_fake_other_works(conn: Any) -> None:
    work, track, units = factories.seed_fake(conn, "fake-book", language="en")
    assert work.content_type == "book" and [u.source_key for u in units] == ["fb-1"]
    assert units[0].unit_type == "one_shot"
