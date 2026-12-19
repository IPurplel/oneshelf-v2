"""Navigation honours a profile's preferred scanlation groups (E44); phase-1 behaviour is unchanged without them."""

from __future__ import annotations

from oneshelf.reader.navigation import neighbours
from tests.unit.reader.test_navigation import unit


def _dupes() -> list:  # type: ignore[type-arg]
    return [
        unit("1", "1", ("A",)),
        unit("2a", "2", ("A",)),
        unit("2b", "2", ("B",)),
        unit("3", "3", ("A",)),
    ]


def test_preferred_group_chosen_among_duplicates() -> None:
    units = _dupes()
    assert neighbours(units, "1", ["B"]) == (None, "2b")  # current is group A, but B is preferred
    assert neighbours(units, "3", ["B"]) == ("2b", None)
    assert neighbours(units, "1", ["A"]) == (None, "2a")


def test_first_preferred_group_in_list_order_wins() -> None:
    units = [*_dupes(), unit("2c", "2", ("C",))]
    units.sort(key=lambda u: u.number or "")
    assert neighbours(units, "1", ["C", "B"])[1] == "2c"
    assert neighbours(units, "1", ["B", "C"])[1] == "2b"


def test_preferred_group_missing_falls_back_without_skipping() -> None:
    # chapter 3 has only group A; preferring B must not skip it or loop: still exactly one chapter forward
    units = [
        unit("1", "1", ("B",)),
        unit("2a", "2", ("A",)),
        unit("3a", "3", ("A",)),
        unit("3b", "3", ("A",)),
    ]
    assert neighbours(units, "1", ["B"]) == (None, "2a")  # B absent on chapter 2 -> the only upload
    assert neighbours(units, "2a", ["B"]) == ("1", "3a")  # B absent on 3 -> current group / source order
    assert neighbours(units, "3a", ["B"]) == (
        "2a",
        None,
    )  # the duplicate 3b is skipped, going back one chapter


def test_missing_preferred_falls_back_to_current_group_then_source_order() -> None:
    units = [unit("1", "1", ("B",)), unit("2a", "2", ("A",)), unit("2b", "2", ("B",))]
    assert neighbours(units, "1", ["Z"])[1] == "2b"  # phase-1 rule: the current unit's group
    plain = [unit("1", "1"), unit("2a", "2", ("A",)), unit("2b", "2", ("B",))]
    assert neighbours(plain, "1", ["Z"])[1] == "2a"  # first in source order


def test_no_preferences_keeps_phase1_behaviour() -> None:
    units = _dupes()
    assert neighbours(units, "1") == neighbours(units, "1", ()) == (None, "2a")
    assert neighbours(units, "3") == ("2a", None)  # the duplicate sharing the current unit's group
