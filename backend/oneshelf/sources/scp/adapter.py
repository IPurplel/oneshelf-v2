"""SCP Foundation wiki (scp-wiki.wikidot.com): collaborative horror and science fiction, CC BY-SA 3.0. SCP
articles and tales, English, text only, read as EPUB built from the article's page.

A work is one wiki page (``source_key`` = its name), with one unit. Search uses the local index of the wiki's
lists. The whole source is horror fiction, so every work carries a content rating: "suggestive", or "erotica" for
the pages the wiki itself tags ``_adult``. The only traffic is on scp-wiki.wikidot.com (shared hosting), one
request per 2 s. Ledger: ``docs/source-ledger/scp.md``.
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
from oneshelf.sources.scp import epub
from oneshelf.sources.scp.catalog_index import KEY, SITE, CatalogIndex, Work, fold, page_key

_NAME = "SCP Foundation"


def _url(key: str) -> str:
    return f"{SITE}/{key}"


def _listing(work: Work) -> Listing:
    return Listing(
        source_key=work.key,
        title=work.title,
        description=f"{'Tale' if work.tale else 'SCP article'} · horror fiction · CC BY-SA 3.0",
        creator=None,  # the lists name no authors; the book itself credits them
        content_type="book",
        original_language="en",
        languages=("en",),
        cover_url=None,
        source_url=_url(work.key),
        content_rating=work.rating,
    )


class ScpAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.SCP_HOSTS, defaults.SCP_CLASSES
        )
        self.info = SourceInfo(
            id="scp",
            name=_NAME,
            kinds=("book",),
            languages=("en",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{SITE}/",
            attribution="SCP Wiki (scpwiki.com) and its authors, CC BY-SA 3.0",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["scp"],
            rating_scheme="mangadex",  # the one scheme the content filter knows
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
        path = None if self._data_dir is None else self._data_dir / "scp_catalog.sqlite"
        self._index = CatalogIndex(path, http, work_dir=self._work_dir)

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("SCP has no settings")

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
            raise SourceError("unavailable", "SCP has no index folder")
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
        words = fold(linked or query).split()
        if page < 1 or not words:
            return SearchResult((), None)
        idx = self._idx()
        idx.ensure()
        size = defaults.SCP_SEARCH_PAGE_SIZE
        if linked is not None:
            one = idx.work(linked)
            shown = one is not None and (content_ratings is None or one.rating in content_ratings)
            found = [one] if one is not None and shown and page == 1 else []
        else:
            found = idx.matching(words, content_ratings, limit=size + 1, offset=(page - 1) * size)
        items = tuple(_listing(w) for w in found[:size])
        return SearchResult(items, page + 1 if len(found) > size else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "SCP has no latest list")

    def resolve_url(self, url: str) -> str | None:
        return page_key(url)

    def _work(self, key: str) -> Work:
        idx = self._idx()
        idx.ensure()
        work = idx.work(key)
        if work is None:
            raise SourceError("not_found", "not an SCP article or tale on the lists")
        return work

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._work(source_key))
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        work = self._work(source_key)
        if language.lower().split("-")[0] != "en":
            return CatalogResult((), complete=True)
        unit = UnitMeta(source_key=work.key, title=work.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if not KEY.fullmatch(unit_key):
            raise SourceError("not_found", "not an SCP page")
        return FileRef(url=_url(unit_key), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        key = page_key(ref.url)
        if key is None or ref.url != _url(key):
            raise SourceError("forbidden_host", "not an SCP page address")
        if ref.format != "epub":
            raise SourceError("capability", "SCP articles are read as EPUB")
        if self._http is None:
            raise SourceError("unavailable", "SCP has no HTTP client bound")
        source = self._http.get_text(ref.url, priority=ticket, accept="text/html")
        if len(source) > defaults.SCP_MAX_PAGE_BYTES:
            raise SourceError("too_large", "the page is too large")
        article = epub.parse_page(source)
        # the index knows the full title; a page may be opened before it is built
        work = self._index.work(key) if self._index is not None and self._index.ready else None
        try:
            title = work.title if work else article.title or key
            epub.write_epub(dest, article, title=title, key=key)
            size = dest.stat().st_size
            if size > max_bytes:
                raise SourceError("too_large", "the book exceeds the size cap")
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)
            raise
        return size

    # ---- not supported ---------------------------------------------------------------------
    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "SCP pictures carry their own licences and are not fetched")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "SCP articles are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "SCP articles are read as EPUB, not as page images")
