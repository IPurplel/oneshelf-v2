"""Source access levels (phase-2 plan 4.2): pure helpers, no I/O."""

from __future__ import annotations

import pytest

from oneshelf.sources.access import capabilities_for, parse_access, unit_availability


def test_parse_access_uses_default_and_accepts_known_levels() -> None:
    assert parse_access({}, "link") == "link"
    assert parse_access({"access": "read"}, "link") == "read"
    assert parse_access({"access": "catalog"}, "read") == "catalog"


@pytest.mark.parametrize("bad", ["x", "", "READ", None, 3])
def test_parse_access_rejects_unknown_values(bad: object) -> None:
    with pytest.raises(ValueError):
        parse_access({"access": bad}, "link")


def test_capabilities_follow_level() -> None:
    assert capabilities_for("link", has_search=False) == {"work", "catalog"}
    assert capabilities_for("catalog", has_search=False) == {"work", "catalog"}
    assert capabilities_for("read", has_search=False) == {"work", "catalog", "pages"}
    assert capabilities_for("read", has_search=True) == {"search", "work", "catalog", "pages"}


def test_unit_availability_only_available_at_read_and_unlocked() -> None:
    assert unit_availability("read", locked=False) == "available"
    assert unit_availability("read", locked=True) == "external"
    assert unit_availability("catalog", locked=False) == "external"
    assert unit_availability("link", locked=False) == "external"


def test_level_literal_matches_defaults() -> None:
    from typing import get_args

    from oneshelf.settings import defaults
    from oneshelf.sources.access import AccessLevel

    assert get_args(AccessLevel) == defaults.SOURCE_ACCESS_LEVELS
