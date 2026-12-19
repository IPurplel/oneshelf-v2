"""Noor Book (نور بوك) adapter. P0 stub: reports unavailable until P2b implements it."""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class NoorBookAdapter(StubAdapter):
    info = SourceInfo(
        id="noorbook",
        name="Noor Book (نور بوك)",
        kinds=("book", "novel"),
        languages=("ar",),
        capabilities=frozenset({"search", "work", "catalog", "book_file"}),
        homepage_url="https://www.noor-book.com/",
        attribution="Noor Book",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["noorbook"],
        rating_scheme=None,
    )
    host_classes: tuple[HostClass, ...] = ()
