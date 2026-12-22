"""xkcd. xkcd by Randall Munroe — CC BY-NC 2.5.

Stub registered by the phase-2d contracts (P2d-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class XkcdAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.XKCD_HOSTS, defaults.XKCD_CLASSES
        )
        self.info = SourceInfo(
            id="xkcd",
            name="xkcd",
            kinds=("comic",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "pages"}),
            homepage_url="https://xkcd.com/",
            attribution="xkcd by Randall Munroe — CC BY-NC 2.5",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["xkcd"],
            rating_scheme=None,
            book_format=None,
        )
