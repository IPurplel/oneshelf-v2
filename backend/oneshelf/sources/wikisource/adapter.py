"""The wiki adapter (``project``): Arabic Wikisource here; English Wikisource and both Wikibooks are thin
subclasses. Text: CC BY-SA 4.0, read from the monthly content export on dumps.wikimedia.org;
the live ``/w/`` API is never used.

A work split over sub-pages ("X", "X/...") is one unit and one book: the top page, then every sub-page. The
unit key is ``b{n}`` for the work ``w{n}``, so it does not change when an export reorders the pages. The ``p{n}``
page keys of earlier versions still open the whole book.

search/latest/work/catalog/fetch_book are all answered from the local index (``catalog_index``); the only requests are
the background export download. See docs/source-ledger/wikisource.md.
"""

from __future__ import annotations

import re
import tempfile
import threading
import time
import zlib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.base import (
    Capability,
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
from oneshelf.sources.wikisource.catalog_index import CatalogIndex, UnitRow, WorkRow
from oneshelf.sources.wikisource.epub import write_epub
from oneshelf.sources.wikisource.project import ARWIKISOURCE, WikiProject
from oneshelf.sources.wikisource.wikitext import to_blocks

_WORK_KEY = re.compile(r"^w\d{1,12}$")
_UNIT_KEY = re.compile(r"^[bp]\d{1,12}$")  # b: the work's book; p: a page (stored by earlier versions)


def _page_url(site: str, title: str) -> str:
    return f"https://{site}/wiki/" + quote(title.replace(" ", "_"), safe="/")


def _page_title(site: str, url: str) -> str | None:
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or port is not None or (parts.hostname or "").lower() != site:
        return None
    if parts.query or not parts.path.startswith("/wiki/"):
        return None
    return unquote(parts.path.removeprefix("/wiki/")).replace("_", " ") or None


def _in_reading_order(title: str, units: list[UnitRow]) -> list[tuple[list[str], UnitRow]]:
    """``(path below the work title, part)``: the top page (empty path) first, then the sub-pages in the index's
    order (the top page's links, then natural title order), each page's own sub-pages right after it."""
    parts = [([] if u.page == title else u.page.removeprefix(f"{title}/").split("/"), u) for u in units]
    rank: dict[tuple[str, ...], int] = {}
    for i, (path, _) in enumerate(parts):
        for depth in range(1, len(path)):
            rank.setdefault(tuple(path[:depth]), i)  # a parent that is no page sits where its first child is
    rank.update({tuple(path): i for i, (path, _) in enumerate(parts)})
    parts.sort(key=lambda p: [rank[tuple(p[0][: d + 1])] for d in range(len(p[0]))])
    return parts


def _book_key(work_key: str) -> str:
    return f"b{work_key[1:]}"


def _listing(project: WikiProject, r: WorkRow) -> Listing:
    return Listing(
        source_key=r.key,
        title=r.title,
        creator=r.author,
        content_type="book",
        original_language=project.language,
        languages=(project.language,),
        source_url=_page_url(project.site, r.title),
    )


class WikisourceAdapter:
    project: WikiProject = ARWIKISOURCE

    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        http: HttpClientLike | None = None,
        clock: Callable[[], float] = time.time,
        work_dir: Path | None = None,
    ) -> None:
        project = self.project
        capabilities: frozenset[Capability] = frozenset({"search", "work", "catalog", "book_file"})
        # no latest list in a wiki that would not start its download for one: no empty row on Discover
        if project.language in defaults.WIKI_LATEST_BUILD_LANGUAGES:
            capabilities |= {"latest"}
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            getattr(defaults, f"{project.prefix}_HOSTS"), getattr(defaults, f"{project.prefix}_CLASSES")
        )
        self.info = SourceInfo(
            id=project.source_id,
            name=project.name,
            kinds=("book",),
            languages=(project.language,),
            capabilities=capabilities,
            homepage_url=f"https://{project.site}/",
            attribution=project.attribution,
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS[project.source_id],
            rating_scheme=None,
            book_format="epub",
        )
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._index: CatalogIndex | None = None
        self._index_lock = threading.RLock()
        self.book_progress: Callable[[int, int | None], None] | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        with self._index_lock:
            if self._index is not None:
                self._index.close()
                self._index = None
            if self._data_dir is not None or self._tmp is not None:
                self._open_index(http)

    def _open_index(self, http: HttpClientLike) -> CatalogIndex:
        """Without a ``data_dir`` the temporary directory is made only when the index is first used."""
        if self._data_dir is None and self._tmp is None:
            self._tmp = tempfile.TemporaryDirectory(prefix=f"oneshelf-{self.project.source_id}-")
        directory = self._data_dir or Path(self._tmp.name)  # type: ignore[union-attr]
        self._index = CatalogIndex(
            directory, http, project=self.project, clock=self._clock, work_dir=self._work_dir
        )
        return self._index

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError(f"{self.project.label} has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()  # first: it unblocks a download in flight
            self._stack = None
        if self._index is not None:
            self._index.close()
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._index is not None and self._index.failed and not self._index.ready:
            return ("unavailable", "the export could not be read")
        return ("ok", None if self._index is None else self._index.progress)

    def _idx(self) -> CatalogIndex:
        with self._index_lock:  # two first requests must not make two builders
            if self._index is not None:
                return self._index
            if self._http is None:
                raise SourceError("unavailable", f"{self.project.label} has no HTTP client bound")
            return self._open_index(self._http)

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index is not None and self._index.building and not self._index.ready

    def resume_interrupted_build(self) -> bool:
        """Called once at startup: continue a build a restart cut off, without waiting for a search."""
        return self._index is not None and self._index.resume_interrupted()

    def start_build(self) -> bool:
        return self._idx().start()

    def wait_built(self, timeout: float) -> bool:
        return self._idx().wait(timeout)

    def index_count(self) -> int:
        return self._idx().count()

    # ---- search / work / catalogue ---------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        if languages and self.project.language not in {x.lower().split("-")[0] for x in languages}:
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        q = query.strip()
        key = self.resolve_url(q)
        if key is not None:
            row = idx.work(key) if page == 1 else None
            return SearchResult((_listing(self.project, row),) if row else (), None)
        rows, more = idx.search(q, max(1, page))
        return SearchResult(
            tuple(_listing(self.project, r) for r in rows), max(1, page) + 1 if more else None
        )

    def resolve_url(self, url: str) -> str | None:
        title = _page_title(self.project.site, url)
        if title is None or self._index is None or not self._index.ready:
            return None
        return self._index.work_by_title(title)

    def _work(self, source_key: str) -> WorkRow:
        if not _WORK_KEY.fullmatch(source_key):
            raise SourceError("not_found", f"not a {self.project.label} work key")
        idx = self._idx()
        idx.ensure()
        row = idx.work(source_key)
        if row is None:
            raise SourceError("not_found", f"no such {self.project.label} text")
        return row

    def _work_of(self, unit_key: str) -> str:
        """The key of the work that a unit key opens."""
        if not _UNIT_KEY.fullmatch(unit_key):
            raise SourceError("not_found", f"not a {self.project.label} unit key")
        if unit_key.startswith("b"):
            return self._work(f"w{unit_key[1:]}").key
        idx = self._idx()
        idx.ensure()
        unit = idx.unit(key=unit_key)
        if unit is None:
            raise SourceError("not_found", f"no such {self.project.label} page")
        return unit.work

    def _pages(self, work_key: str) -> list[UnitRow]:
        units = self._idx().units(work_key)
        if not units:  # the index was replaced between two reads
            raise SourceError("not_found", f"no such {self.project.label} text")
        return units

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The most recently created works in the local index (highest page id first), listed works only, as
        search lists them; no request. Like search, it raises ``catalog_building`` until the index exists."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        idx = self._idx()
        if self.project.language not in defaults.WIKI_LATEST_BUILD_LANGUAGES and not idx.ready:
            # Discover asks every source with a latest list; a wiki in a language the household's profiles do
            # not read by default must not download its export for that. A search (or a built index) starts it.
            return SearchResult((), None)
        idx.ensure()
        rows, more = idx.latest(page)
        more = more and page < defaults.LATEST_MAX_PAGE
        return SearchResult(tuple(_listing(self.project, r) for r in rows), page + 1 if more else None)

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self.project, self._work(source_key))
        return WorkMeta(
            **{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction=self.project.direction
        )

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        work = self._work(source_key)
        key = _book_key(work.key)
        units = (UnitMeta(source_key=key, title=work.title, unit_type="one_shot", availability="available"),)
        if progress is not None:
            progress(units)
        return CatalogResult(units, complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        # The URL names the page; it is never requested (the text comes from the local index).
        # Every key of a work names the same book.
        first = self._pages(self._work_of(unit_key))[0]
        return FileRef(url=_page_url(self.project.site, first.page), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", f"{self.project.label} texts are read as EPUB")
        page = _page_title(self.project.site, ref.url)
        if page is None:
            raise SourceError("forbidden_host", f"not a {self.project.site} page")
        idx = self._idx()
        idx.ensure()
        unit = idx.unit(page=page)
        work = None if unit is None else idx.work(unit.work)
        if work is None:
            raise SourceError("not_found", f"no such {self.project.label} page")
        sections, has_root, cut = self._book_sections(work, self._pages(work.key))
        if not sections:
            if cut:
                raise SourceError("too_large", "the book exceeds the size cap")
            raise SourceError("not_found", f"this {self.project.label} text is empty")
        source_url = _page_url(self.project.site, work.title) if has_root else ref.url

        def build(count: int) -> int:
            kept = sections[:count]
            if cut or count < len(sections):  # a shortened book says where the rest is
                kept = [*kept[:-1], [*kept[-1], ("p", self.project.truncated + source_url)]]
            return write_epub(
                dest,
                kept,
                title=work.title,
                author=work.author,
                identifier=_book_key(work.key),
                source_url=source_url,
                project=self.project,
            )

        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        try:
            size = build(len(sections))
            if size > cap:  # keep the most sections that fit (binary search; a book this big is rare)
                fits, over = 0, len(sections)
                while over - fits > 1:
                    mid = (fits + over) // 2
                    fits, over = (mid, over) if build(mid) <= cap else (fits, mid)
                if not fits:
                    raise SourceError("too_large", "the book exceeds the size cap")
                size = build(fits)
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        if self.book_progress is not None:
            self.book_progress(size, size)
        return size

    def _book_sections(
        self, work: WorkRow, units: list[UnitRow]
    ) -> tuple[list[list[tuple[str, str]]], bool, bool]:
        """The book's sections from the local index, whether the work has a top page, and whether a limit
        left pages out."""
        top, bodies = self._idx().texts(work.key)
        parts = _in_reading_order(work.title, units)
        has_root = top is not None or any(not path for path, _ in parts)
        pages: list[tuple[list[str], bytes]] = [] if top is None else [([], top)]
        pages += [(path, bodies[u.key]) for path, u in parts if u.key in bodies]
        sections: list[list[tuple[str, str]]] = []
        size = 0
        for path, body in pages:
            if len(sections) >= self.project.limit("BOOK_MAX_SECTIONS"):
                return sections, has_root, True
            text = zlib.decompress(body)
            size += len(text)
            if size > self.project.limit("BOOK_MAX_TEXT_BYTES"):
                return sections, has_root, True
            blocks = to_blocks(text.decode(), self.project.dialect)
            if not blocks:
                continue
            if path:
                blocks.insert(0, (f"h{min(len(path) + 1, 3)}", path[-1]))
            sections.append(blocks)
        return sections, has_root, False

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", f"{self.project.label} has no covers")

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", f"{self.project.label} is read as an EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", f"{self.project.label} is read as an EPUB, not as page images")
