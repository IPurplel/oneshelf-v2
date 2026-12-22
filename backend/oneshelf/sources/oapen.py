"""OAPEN Library. OAPEN Library — open-access books, licence per book.

Stub registered by the phase-2d contracts (P2d-0); the owning package replaces this file.
"""

from __future__ import annotations

from pathlib import Path

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class OapenAdapter(StubAdapter):
    def __init__(self, *, data_dir: Path | None = None) -> None:
        self._data_dir = data_dir
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.OAPEN_HOSTS, defaults.OAPEN_CLASSES
        )
        self.info = SourceInfo(
            id="oapen",
            name="OAPEN Library",
            kinds=("book",),
            languages=("en", "ar"),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://library.oapen.org/",
            attribution="OAPEN Library — open-access books, licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["oapen"],
            rating_scheme=None,
            book_format="pdf",
        )
