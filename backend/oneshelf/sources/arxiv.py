"""arXiv: papers as PDF (metadata CC0). STUB (phase-2 package P2-0).

Correct ``info`` and host classes; every call refuses with ``disabled``; status is ``unavailable``. P2-4 replaces
this file. ``defaults.ARXIV_REDUCED`` (owner decision O-15, V-4) removes ``search``: links and ids only.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import Capability, HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter

ORIGIN = "https://arxiv.org"


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.ARXIV_HOSTS, defaults.ARXIV_CLASSES)


class ArxivAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes = host_classes_from_defaults()
        caps: set[Capability] = {"work", "catalog", "book_file"}
        if not defaults.ARXIV_REDUCED:
            caps.add("search")
        self.info = SourceInfo(
            id="arxiv",
            name="arXiv",
            kinds=("paper",),
            languages=("en",),
            capabilities=frozenset(caps),
            homepage_url=f"{ORIGIN}/",
            attribution="arXiv.org — metadata CC0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["arxiv"],
            rating_scheme=None,
            book_format="pdf",
        )
