"""Arabic Collections Online (المجموعات العربية على الإنترنت, NYU): public-domain Arabic books as PDF.

Stub registered by the phase-2b contracts (P2b-0); the owning package replaces this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter


class AcoAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.ACO_HOSTS, defaults.ACO_CLASSES
        )
        self.info = SourceInfo(
            id="aco",
            name="Arabic Collections Online",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://aco.dlib.nyu.edu/",
            attribution="Arabic Collections Online — NYU and partner libraries, public domain",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["aco"],
            rating_scheme=None,
            book_format="pdf",
        )
