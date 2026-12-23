"""Ebooks libres et gratuits. Ebooks libres et gratuits — free non-commercial use.

Stub registered by the phase-2f contracts (P2f-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class EbooksLibresAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.EBOOKSLIBRES_HOSTS, defaults.EBOOKSLIBRES_CLASSES
        )
        self.info = SourceInfo(
            id="ebookslibres",
            name="Ebooks libres et gratuits",
            kinds=("book",),
            languages=("fr",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://www.ebooksgratuits.com/",
            attribution="Ebooks libres et gratuits — free non-commercial use",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["ebookslibres"],
            rating_scheme=None,
            book_format="epub",
        )
