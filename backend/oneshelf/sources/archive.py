"""Internet Archive (أرشيف الإنترنت): openly licensed and public-domain texts, Arabic first.

Stub registered by the phase-2b contracts (P2b-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class ArchiveAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.ARCHIVE_HOSTS, defaults.ARCHIVE_CLASSES
        )
        self.info = SourceInfo(
            id="archive",
            name="Internet Archive",
            kinds=("book",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://archive.org/",
            attribution="Internet Archive — items with an open licence or the public-domain mark",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["archive"],
            rating_scheme=None,
            book_format="pdf",
        )
