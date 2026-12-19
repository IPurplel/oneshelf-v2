"""3asq (العاشق) adapter. P0 stub: reports unavailable until P2b implements it."""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class ThreeAsqAdapter(StubAdapter):
    info = SourceInfo(
        id="3asq",
        name="3asq (العاشق)",
        kinds=("manga", "manhwa", "manhua"),
        languages=("ar",),
        capabilities=frozenset({"search", "work", "catalog", "pages"}),
        homepage_url="https://3asq.online/",
        attribution="3asq",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["3asq"],
        rating_scheme=None,
        progressive_catalog=True,
    )
    host_classes: tuple[HostClass, ...] = ()
