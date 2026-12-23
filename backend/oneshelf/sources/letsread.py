"""Let's Read. Let's Read, The Asia Foundation — Creative Commons licence per book.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class LetsReadAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.LETSREAD_HOSTS, defaults.LETSREAD_CLASSES
        )
        self.info = SourceInfo(
            id="letsread",
            name="Let's Read",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://www.letsreadasia.org/",
            attribution="Let's Read, The Asia Foundation — Creative Commons licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["letsread"],
            rating_scheme=None,
            book_format="epub",
        )
