"""Standard Ebooks: public-domain English editions via the public website (O-14). STUB (P2-0).

Correct ``info`` and host classes; every call refuses with ``disabled``; status is ``unavailable``. P2-5 replaces
this file.
"""

from __future__ import annotations

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import HostClass, SourceInfo
from oneshelf.sources.registry_core import StubAdapter

ORIGIN = "https://standardebooks.org"


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.STANDARDEBOOKS_HOSTS, defaults.STANDARDEBOOKS_CLASSES)


class StandardEbooksAdapter(StubAdapter):
    def __init__(self) -> None:
        self.host_classes = host_classes_from_defaults()
        self.info = SourceInfo(
            id="standardebooks",
            name="Standard Ebooks",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Standard Ebooks — CC0 public-domain editions",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["standardebooks"],
            rating_scheme=None,
            book_format="epub",
        )
