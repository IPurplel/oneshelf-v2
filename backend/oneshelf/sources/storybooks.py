"""قصص Global Storybooks. Global Storybooks / African Storybook — Creative Commons licence per story.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class StorybooksAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.STORYBOOKS_HOSTS, defaults.STORYBOOKS_CLASSES
        )
        self.info = SourceInfo(
            id="storybooks",
            name="قصص Global Storybooks",
            kinds=("book",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://globalstorybooks.net/",
            attribution="Global Storybooks / African Storybook — Creative Commons licence per story",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["storybooks"],
            rating_scheme=None,
            book_format="epub",
        )
