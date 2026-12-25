"""Project Gutenberg Australia (gutenberg.net.au): books that are public domain in Australia. A collection of
its own, not the ``gutenberg`` source. English, read as EPUB: the site's own file where it has one, else built
from the book's HTML page.

A work is one item of the author lists, with one unit per volume. Search uses the local index of those lists.
The only traffic is on gutenberg.net.au. Ledger: ``docs/source-ledger/pgau.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote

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
from oneshelf.sources.pgau import epub
from oneshelf.sources.pgau.catalog_index import KEY, SITE, Book, CatalogIndex, book_key, epub_path, fold

_NAME = "Project Gutenberg Australia"


def _url(key: str) -> str:
    return f"{SITE}/{key}.html"


def _listing(book: Book) -> Listing:
    published = f" First published {book.year}." if book.year else ""
    return Listing(
        source_key=book.key,
        title=book.title,
        description=f"Public domain in Australia.{published}",
        creator=book.author,
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=None,
        source_url=_url(book.key),
        content_rating=None,
    )


class PgauAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.PGAU_HOSTS, defaults.PGAU_CLASSES
        )
        self.info = SourceInfo(
            id="pgau",
            name=_NAME,
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{SITE}/",
            attribution=_NAME,
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["pgau"],
            rating_scheme=None,
            book_format="epub",
        )
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._http = http
        self._stack: HttpStack | None = None
        self._index: CatalogIndex | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        path = None if self._data_dir is None else self._data_dir / "pgau_catalog.sqlite"
        self._index = CatalogIndex(path, http, work_dir=self._work_dir)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Gutenberg Australia has no settings")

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

    def _idx(self) -> CatalogIndex:
        if self._index is None or self._index.path is None:
            raise SourceError("unavailable", "Gutenberg Australia has no index folder")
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
            found = [b for b in (idx.book_of_unit(linked),) if b is not None]
        else:
            found = idx.matching(words)
        size = defaults.PGAU_SEARCH_PAGE_SIZE
        items = tuple(_listing(b) for b in found[(page - 1) * size : page * size])
        return SearchResult(items, page + 1 if page * size < len(found) else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "Gutenberg Australia has no latest list")

    def resolve_url(self, url: str) -> str | None:
        return book_key(url)

    def _book(self, key: str) -> Book:
        idx = self._idx()
        idx.ensure()
        book = idx.book(key)
        if book is None:
            raise SourceError("not_found", "no such book on the lists")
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
        several = len(book.volumes) > 1
        units = tuple(
            UnitMeta(
                source_key=key,
                title=f"{book.title}, {label or f'Part {n}'}" if several else book.title,
                unit_type="other" if several else "one_shot",
                availability="available",
            )
            for n, (key, label) in enumerate(book.volumes, 1)
        )
        if progress is not None:
            progress(units)
        return CatalogResult(units, complete=True)

    # ---- book file -------------------------------------------------------------------------
    def _unit(self, key: str) -> Book:
        if not KEY.fullmatch(key):
            raise SourceError("not_found", "not a Gutenberg Australia book")
        idx = self._idx()
        idx.ensure()
        book = idx.book_of_unit(key)
        if book is None:
            raise SourceError("not_found", "no such book on the lists")
        return book

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        book = self._unit(unit_key)
        if book.epub is not None:
            return FileRef(url=SITE + quote(book.epub), format="epub")
        return FileRef(url=_url(unit_key), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Gutenberg Australia books are read as EPUB")
        if self._http is None:
            raise SourceError("unavailable", "Gutenberg Australia has no HTTP client bound")
        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        path = unquote(ref.url.removeprefix(SITE))
        if ref.url == SITE + quote(path) and epub_path(path):
            try:
                return self._fetch_epub(ref.url, dest, cap, ticket)
            except SourceError as e:
                key = self._idx().unit_of_epub(path)
                if e.code != "not_found" or key is None:
                    raise
                return self._build_epub(key, dest, cap, ticket)  # a dead link: the HTML page still reads
        key = book_key(ref.url)
        if key is None or ref.url != _url(key):
            raise SourceError("forbidden_host", "not a Gutenberg Australia book address")
        return self._build_epub(key, dest, cap, ticket)

    def _fetch_epub(self, url: str, dest: Path, cap: int, ticket: Ticket) -> int:
        assert self._http is not None  # noqa: S101
        size = self._http.download(url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress)
        with dest.open("rb") as f:
            head = f.read(4)
        if head != b"PK\x03\x04":
            dest.unlink(missing_ok=True)  # a whole answer, but not a book
            raise SourceError("unavailable", "the download was not an EPUB")
        return size

    def _build_epub(self, key: str, dest: Path, cap: int, ticket: Ticket) -> int:
        assert self._http is not None  # noqa: S101
        data = self._http.get_bytes(_url(key), priority=ticket, max_bytes=h.HTML_MAX_BYTES).data
        page = epub.parse_page(data)
        # the index knows the title; a pasted address may be opened before it is built
        idx = self._index
        book = idx.book_of_unit(key) if idx is not None and idx.ready else None
        try:
            epub.write_epub(
                dest,
                page,
                title=book.title if book else key.rsplit("/", 1)[-1],
                author=book.author if book else None,
                url=_url(key),
                key=key,
            )
            size = dest.stat().st_size
            if size > cap:
                raise SourceError("too_large", "the book exceeds the size cap")
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)
            raise
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Gutenberg Australia has no cover address")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Gutenberg Australia books are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Gutenberg Australia books are read as EPUB, not as page images")
