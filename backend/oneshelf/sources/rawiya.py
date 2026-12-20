"""Rawiya (راوية): Arabic novels and stories posted by their authors; each chapter read as EPUB built on the server.

Stub registered by the phase-2c contracts (P2c-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class RawiyaAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.RAWIYA_HOSTS, defaults.RAWIYA_CLASSES
        )
        self.info = SourceInfo(
            id="rawiya",
            name="راوية",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://rawiyaih.com/",
            attribution="راوية — روايات ينشرها كتّابها",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["rawiya"],
            rating_scheme=None,
            book_format="epub",
        )
