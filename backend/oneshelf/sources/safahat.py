"""Safahat / Hindawi (صفحات · مؤسسة هنداوي): Arabic books. STUB (phase-2 package P2-0).

Correct ``info`` and host classes; every call refuses with ``disabled``; status is ``unavailable``. P2-3 replaces
this file. ``book_file`` is declared only when ``defaults.SAFAHAT_BOOK_FILES_ENABLED`` (owner decision O-13, V-3).
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import Capability, HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter

ORIGIN = "https://www.safahat.org"


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.SAFAHAT_HOSTS, defaults.SAFAHAT_CLASSES)


class SafahatAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes = host_classes_from_defaults()
        caps: set[Capability] = {"search", "work", "catalog"}
        if defaults.SAFAHAT_BOOK_FILES_ENABLED:
            caps.add("book_file")
        self.info = SourceInfo(
            id="safahat",
            name="صفحات · Safahat (هنداوي)",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset(caps),
            homepage_url=f"{ORIGIN}/",
            attribution="مؤسسة هنداوي",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["safahat"],
            rating_scheme=None,
            book_format="epub",
        )
