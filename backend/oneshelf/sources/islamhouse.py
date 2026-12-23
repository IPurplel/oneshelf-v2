"""دار الإسلام · IslamHouse. IslamHouse.com — republishing allowed with the source cited and the text unaltered.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class IslamHouseAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.ISLAMHOUSE_HOSTS, defaults.ISLAMHOUSE_CLASSES
        )
        self.info = SourceInfo(
            id="islamhouse",
            name="دار الإسلام · IslamHouse",
            kinds=("book",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://islamhouse.com/",
            attribution="IslamHouse.com — republishing allowed with the source cited and the text unaltered",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["islamhouse"],
            rating_scheme=None,
            book_format="pdf",
        )
