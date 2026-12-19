"""Source access levels (CONTRACT FILE; docs/plan/phase-2.md 4.2). Pure functions, no I/O.

``link``: paste a work URL, show title/cover, open on the source. ``catalog``: also list the units (each opens
on the source). ``read``: also show the free units' pages inside OneShelf. The level is an owner-only source
setting (``settings.access``, E19); adapters rebuild their capabilities from it in ``configure()``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from oneshelf.settings import defaults
from oneshelf.sources.base import Capability

AccessLevel = Literal["link", "catalog", "read"]


def parse_access(settings: Mapping[str, Any], default: AccessLevel) -> AccessLevel:
    """The ``access`` setting, or ``default`` when absent. ValueError on anything else (E19 maps it to 422)."""
    if "access" not in settings:
        return default
    value = settings["access"]
    if value not in defaults.SOURCE_ACCESS_LEVELS:
        raise ValueError(f"access must be one of {', '.join(defaults.SOURCE_ACCESS_LEVELS)}")
    return value


def capabilities_for(level: AccessLevel, *, has_search: bool) -> frozenset[Capability]:
    caps: set[Capability] = {"work", "catalog"}
    if level == "read":
        caps.add("pages")
    if has_search:
        caps.add("search")
    return frozenset(caps)


def unit_availability(level: AccessLevel, *, locked: bool) -> Literal["available", "external"]:
    """``available`` only at ``read`` and only for a unit a signed-out visitor can open (never paid/locked)."""
    return "available" if level == "read" and not locked else "external"


def effective_level(level: AccessLevel, read_built: bool) -> AccessLevel:
    """A stored ``read`` behaves as ``catalog`` while the adapter's ``read`` path is not built (O-11/O-12)."""
    return level if read_built or level != "read" else "catalog"


def advertised_levels(read_built: bool) -> tuple[AccessLevel, ...]:
    """Only the levels that are built are offered to the owner (E18 ``access_levels``)."""
    return ("link", "catalog", "read") if read_built else ("link", "catalog")
