"""A Celebration of Women Writers (digital.library.upenn.edu/women): the site's own editions of books by and
about women whose US copyright has expired. English, read as EPUB built from the book's HTML pages.

A work is one book (``source_key`` = its path without ``.html``), with one unit. Search uses the local index of
the site's lists; books published after 1926, children's books and religious books are not listed. The only
traffic is on digital.library.upenn.edu, one request per 5 s (robots ``Crawl-delay``). Ledger:
``docs/source-ledger/womenwriters.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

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
from oneshelf.sources.womenwriters import epub
from oneshelf.sources.womenwriters.catalog_index import KEY, SITE, Book, CatalogIndex, book_key, fold

_NAME = "A Celebration of Women Writers"


def _url(key: str) -> str:
    return f"{SITE}/{key}.html"


def _listing(book: Book) -> Listing:
    return Listing(
        source_key=book.key,
        title=book.title,
        description=f"Public domain. {book.published}",
        creator=book.author,
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=None,
        source_url=_url(book.key),
        content_rating=None,
    )


def _page_number(name: str) -> int:
    stem = name.removesuffix(".html")
    return int(stem) if stem.isascii() and stem.isdigit() else -1


class WomenWritersAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.WOMENWRITERS_HOSTS, defaults.WOMENWRITERS_CLASSES
        )
        self.info = SourceInfo(
            id="womenwriters",
            name=_NAME,
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{SITE}/",
            attribution=f"{_NAME}, edited by Mary Mark Ockerbloom",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["womenwriters"],
            rating_scheme=None,
            book_format="epub",
        )
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._http = http
        self._stack: HttpStack | None = None
        self._index: CatalogIndex | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        path = None if self._data_dir is None else self._data_dir / "womenwriters_catalog.sqlite"
        self._index = CatalogIndex(path, http, work_dir=self._work_dir)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Women Writers has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect"):
            return ("unavailable", err)
        return ("ok", None)

    def _idx(self) -> CatalogIndex:
        if self._index is None or self._index.path is None:
            raise SourceError("unavailable", "Women Writers has no index folder")
        return self._index

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index is not None and self._index.building

    def start_build(self) -> bool:
        return self._idx().start()

    def rebuild(self) -> bool:
        return self._idx().start(force=True)

    def wait_built(self, timeout: float) -> bool:
        return self._idx().wait(timeout)

    def index_count(self) -> int:
        return self._idx().count()

    # ---- search / work ---------------------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        if languages and "en" not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        linked = self.resolve_url(query)
        words = fold(query).split()
        if page < 1 or not (linked or words):
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        if linked is not None:
            found = [b for b in (idx.book(linked),) if b is not None]
        else:
            found = idx.matching(words)
        size = defaults.WOMENWRITERS_SEARCH_PAGE_SIZE
        items = tuple(_listing(b) for b in found[(page - 1) * size : page * size])
        return SearchResult(items, page + 1 if page * size < len(found) else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "Women Writers has no latest list")

    def resolve_url(self, url: str) -> str | None:
        return book_key(url)

    def _book(self, key: str) -> Book:
        idx = self._idx()
        idx.ensure()
        book = idx.book(key)
        if book is None:
            raise SourceError("not_found", "no such book on the list")
        return book

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._book(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        book = self._book(source_key)
        if language.lower().split("-")[0] != "en":
            return CatalogResult((), complete=True)
        unit = UnitMeta(source_key=book.key, title=book.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if not KEY.fullmatch(unit_key):
            raise SourceError("not_found", "not a Women Writers book")
        return FileRef(url=_url(unit_key), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        key = book_key(ref.url)
        if key is None or ref.url != _url(key):
            raise SourceError("forbidden_host", "not a Women Writers book address")
        if ref.format != "epub":
            raise SourceError("capability", "Women Writers books are read as EPUB")
        if self._http is None:
            raise SourceError("unavailable", "Women Writers has no HTTP client bound")
        folder, name = ref.url.rsplit("/", 1)
        # the book's page, then the pages of its own folder it leads to (chapters, further volumes)
        queue, total = [name], 0
        read: list[tuple[int, epub.Page]] = []
        for number, page_name in enumerate(queue, 1):
            if number > defaults.WOMENWRITERS_MAX_PAGES:
                raise SourceError("too_large", "the book has too many pages")
            try:
                source = self._http.get_text(f"{folder}/{page_name}", priority=ticket, accept="text/html")
            except SourceError as e:
                if number == 1 or e.code != "not_found":
                    raise
                continue  # a dead link inside the book does not take the book with it
            total += len(source)
            if total > defaults.WOMENWRITERS_MAX_SOURCE_BYTES:
                raise SourceError("too_large", "the book is too large")
            try:
                page = epub.parse_page(source)
            except SourceError:
                if number == 1:
                    raise
                continue  # a page of pictures only
            read.append((_page_number(page_name), page))
            queue.extend(s for s in page.siblings if s not in queue)
        # pages named by their page number (261.html) are read in that order: a preface may mention a later one
        read.sort(key=lambda r: r[0])
        pages = [page for _, page in read]
        # the index knows the title; a pasted address may be opened before it is built
        book = self._index.book(key) if self._index is not None and self._index.ready else None
        try:
            epub.write_epub(
                dest,
                pages,
                title=book.title if book else key.rsplit("/", 1)[-1],
                author=book.author if book else None,
                published=book.published if book else "",
                url=ref.url,
                key=key,
            )
            size = dest.stat().st_size
            if size > max_bytes:
                raise SourceError("too_large", "the book exceeds the size cap")
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)
            raise
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Women Writers books carry no covers")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Women Writers books are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Women Writers books are read as EPUB, not as page images")
