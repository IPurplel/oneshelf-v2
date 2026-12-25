"""Free novels: books their authors released under Creative Commons, each from the author's own site.

The catalogue is the fixed list ``defaults.FREENOVELS_BOOKS``, so search and the work screen make no request. The
only traffic is the EPUB, saved as the author publishes it (several licences are NoDerivatives). No covers: the
licences are for the text, and Doctorow states that the cover art is not free. One host class per author host.
Ledger: ``docs/source-ledger/freenovels.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
    HttpClientLike,
    Listing,
    PageDescriptor,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

_EPUB_MAGIC = b"PK\x03\x04"


def _known(key: str) -> str:
    if key not in defaults.FREENOVELS_BOOKS:
        raise SourceError("not_found", "no such book")
    return key


def _listing(key: str) -> Listing:
    book = defaults.FREENOVELS_BOOKS[key]
    return Listing(
        source_key=key,
        title=book["title"],
        description=f"{book['licence']} · {book['about']}",
        creator=book["authors"],
        content_type="book",
        original_language="en",
        languages=("en",),
        source_url=book["page"],
    )


class FreeNovelsAdapter:
    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.FREENOVELS_HOSTS, defaults.FREENOVELS_CLASSES
        )
        self.info = SourceInfo(
            id="freenovels",
            name="Free Novels",
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url="https://craphound.com/",
            attribution="Cory Doctorow, Charles Stross, Rudy Rucker — Creative Commons licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["freenovels"],
            rating_scheme=None,
            book_format="epub",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("this source has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = h.normalize_title(query).split()
        if not words or page != 1:
            return SearchResult((), None)
        pasted = self.resolve_url(query)
        if pasted is not None:
            return SearchResult((_listing(pasted),), None)
        hits: list[tuple[bool, str]] = []
        for key, book in defaults.FREENOVELS_BOOKS.items():
            title = h.normalize_title(book["title"])
            hay = f"{title} {h.normalize_title(f'{book["about"]} {book["authors"]}')}"
            if all(w in hay for w in words):
                hits.append((not all(w in title for w in words), key))
        hits.sort(key=lambda hit: hit[0])  # title matches first, else the list's own order
        return SearchResult(tuple(_listing(key) for _, key in hits), None)

    def resolve_url(self, url: str) -> str | None:
        """An author's download page or EPUB link of a listed book, with http or https."""
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme not in ("http", "https") or port is not None:
            return None
        wanted = (parts.hostname, parts.path.rstrip("/"))
        for key, book in defaults.FREENOVELS_BOOKS.items():
            for known in (urlsplit(book["page"]), urlsplit(book["file"])):
                if wanted == (known.hostname, known.path.rstrip("/")):
                    return key
        return None

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "a fixed list has no latest")

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(_known(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        book = defaults.FREENOVELS_BOOKS[_known(source_key)]
        unit = UnitMeta(
            source_key=source_key, title=book["title"], unit_type="one_shot", availability="available"
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- the EPUB --------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        return FileRef(url=defaults.FREENOVELS_BOOKS[_known(unit_key)]["file"], format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "these books are read as EPUB")
        if ref.url not in {book["file"] for book in defaults.FREENOVELS_BOOKS.values()}:
            raise SourceError("forbidden_host", "not a listed EPUB")
        if self._http is None:
            raise SourceError("unavailable", "no HTTP client bound")
        # http.download keeps a partial file only when a later try can resume it (Range)
        size = self._http.download(
            ref.url,
            dest,
            priority=ticket,
            max_bytes=min(max_bytes, defaults.BOOK_MAX_BYTES),
            on_progress=self.book_progress,
        )
        with dest.open("rb") as f:
            head = f.read(len(_EPUB_MAGIC))
        if head != _EPUB_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not an EPUB")
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "the authors do not license the cover art")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "these books are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "these books are read as EPUB, not as page images")
