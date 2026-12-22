"""OpenStax. OpenStax, Rice University — Creative Commons licence per book.

Stub registered by the phase-2e contracts (P2e-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class OpenStaxAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.OPENSTAX_HOSTS, defaults.OPENSTAX_CLASSES
        )
        self.info = SourceInfo(
            id="openstax",
            name="OpenStax",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://openstax.org/",
            attribution="OpenStax, Rice University — Creative Commons licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["openstax"],
            rating_scheme=None,
            book_format="pdf",
        )
