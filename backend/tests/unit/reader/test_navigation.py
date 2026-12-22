from __future__ import annotations

from dataclasses import replace

from oneshelf.library.catalog_read import UnitRow
from oneshelf.reader.navigation import neighbours


def unit(
    uid: str,
    number: str | None,
    groups: tuple[str, ...] = (),
    availability: str = "available",
    missing: bool = False,
) -> UnitRow:
    return UnitRow(
        id=uid,
        track_id="t",
        source_key=uid,
        title=None,
        number=number,
        volume=None,
        unit_type="chapter",
        source_order=0.0,
        published_at=None,
        availability=availability,
        external_url=None,
        groups=groups,
        page_count=None,
        first_seen_at="x",
        last_seen_at="x",
        missing_since="x" if missing else None,
    )


def test_duplicate_uploads_are_skipped_and_group_preferred() -> None:
    units = [unit("1", "1", ("A",)), unit("2a", "2", ("A",)), unit("2b", "2", ("B",)), unit("3", "3")]
    assert neighbours(units, "1") == (None, "2a")  # group A matches the current chapter's group
    assert neighbours(units, "2a") == ("1", "3")  # 2b is the same chapter number: skipped
    assert neighbours(units, "3") == ("2b", None)  # no group overlap: the closest one
    b_units = [unit("1", "1", ("B",)), *units[1:]]
    assert neighbours(b_units, "1")[1] == "2b"


def test_external_included_missing_and_unavailable_skipped() -> None:
    units = [
        unit("1", "1"),
        unit("g", "2", missing=True),
        unit("u", "3", availability="unavailable"),
        unit("e", "4", availability="external"),
        unit("5", "5"),
    ]
    assert neighbours(units, "1") == (None, "e")
    assert neighbours(units, "5") == ("e", None)


def test_never_numeric_source_order_wins() -> None:
    units = [unit("a", "10"), unit("b", "9"), unit("c", "Extra"), unit("d", None)]
    assert neighbours(units, "a") == (None, "b")
    assert neighbours(units, "b") == ("a", "c")
    assert neighbours(units, "c") == ("b", "d")
    assert neighbours(units, "d") == ("c", None)


def test_unknown_current_unit() -> None:
    assert neighbours([unit("a", "1")], "zzz") == (None, None)


def test_the_same_number_in_another_volume_is_another_chapter() -> None:
    units = [replace(unit(str(v), "1"), volume=str(v)) for v in (1, 2, 3)]
    assert neighbours(units, "1") == (None, "2")
    assert neighbours(units, "3") == ("2", None)


def test_a_missing_volume_still_matches_the_number() -> None:
    units = [replace(unit("a", "1"), volume="1"), unit("b", "1"), replace(unit("c", "2"), volume="1")]
    assert neighbours(units, "a") == (None, "c")
    assert neighbours(units, "b") == (None, "c")
