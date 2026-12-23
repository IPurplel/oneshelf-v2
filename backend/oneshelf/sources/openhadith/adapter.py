"""Open Hadith Data adapter: the nine hadith books of github.com/mhashim6/Open-Hadith-Data (ODbL 1.0).

One work and one unit per book. The book list is fixed, so title search and the work page need no request. The
only download is the pinned commit's archive (codeload.github.com), turned into a local index that answers the
hadith search and from which each book's EPUB is built. See docs/source-ledger/openhadith.md.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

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
from oneshelf.sources.openhadith.books import BOOKS, BY_KEY, Book
from oneshelf.sources.openhadith.catalog_index import HadithIndex
from oneshelf.sources.openhadith.epub import ATTRIBUTION, build_epub, chapter_title
from oneshelf.sources.openiti.normalize import terms

REPO = "https://github.com/mhashim6/Open-Hadith-Data"
_REPO_PATH = "/mhashim6/Open-Hadith-Data/"


def _book(key: str) -> Book:
    book = BY_KEY.get(key)
    if book is None:
        raise SourceError("not_found", "no such hadith book")
    return book


def _tree_url(book: Book) -> str:
    return f"{REPO}/tree/{defaults.OPENHADITH_REF}/{book.folder}"


def _listing(book: Book, description: str | None = None) -> Listing:
    return Listing(
        source_key=book.key,
        title=book.title,
        alt_titles=(book.latin,),
        description=description or f"{book.latin} · {book.author}",
        creator=book.author,
        content_type="book",
        original_language="ar",
        languages=("ar",),
        cover_url=None,
        source_url=_tree_url(book),
        content_rating=None,
    )


def _title_matches(book: Book, words: Sequence[str]) -> bool:
    have = terms(f"{book.title} {book.latin} {book.author}")
    return all(any(t.startswith(w) for t in have) for w in words)


class OpenHadithAdapter:
    def __init__(
        self,
        *,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
        http: HttpClientLike | None = None,
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.OPENHADITH_HOSTS, defaults.OPENHADITH_CLASSES
        )
        self.info = SourceInfo(
            id="openhadith",
            name="كتب الحديث التسعة · Open Hadith Data",
            kinds=("book",),
            languages=("ar",),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=REPO,
            attribution=ATTRIBUTION,
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["openhadith"],
            rating_scheme=None,
            book_format="epub",
        )
        self._data_dir = data_dir
        self._work_dir = work_dir
        self._stack: HttpStack | None = None
        self._index: HadithIndex | None = None
        self._http: HttpClientLike | None = None
        if http is not None:
            self.bind_http(http)

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http
        if self._data_dir is not None:
            ref = defaults.OPENHADITH_REF
            self._index = HadithIndex(
                self._data_dir / "openhadith_index.sqlite",
                http,
                f"https://codeload.github.com{_REPO_PATH}tar.gz/{ref}",
                ref,
                work_dir=self._work_dir,
            )

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Open Hadith Data has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        return ("ok", None)

    def _idx(self) -> HadithIndex:
        if self._index is None:
            raise SourceError("unavailable", "Open Hadith Data has no index")
        return self._index

    # ---- index lifecycle -------------------------------------------------------------------
    @property
    def catalog_building(self) -> bool:
        return self._index is not None and self._index.building

    def start_build(self) -> bool:
        return self._idx().start()

    def wait_built(self, timeout: float) -> bool:
        return self._idx().wait(timeout)

    def index_count(self) -> int:
        return self._idx().count()

    def resume_interrupted_build(self) -> bool:
        """Startup: a restart before the index is installed leaves the archive, or a part of it, behind."""
        idx = self._index
        if idx is None or not (idx.archive.exists() or idx.part.exists()):
            return False
        if idx.ready:
            idx.archive.unlink(missing_ok=True)
            idx.part.unlink(missing_ok=True)
            return False
        return idx.start()

    # ---- search / work / units -------------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        if page != 1 or (languages and "ar" not in {x.lower().split("-")[0] for x in languages}):
            return SearchResult((), None)
        key = self.resolve_url(query)
        if key is not None:
            return SearchResult((_listing(BY_KEY[key]),), None)
        words = terms(query)
        if not words:
            return SearchResult((), None)
        items = [_listing(b) for b in BOOKS if _title_matches(b, words)]
        named = {i.source_key for i in items}
        idx = self._idx()
        if not idx.ready:
            if items:
                idx.start()
            else:
                idx.ensure()
            return SearchResult(tuple(items), None)
        size = defaults.OPENHADITH_CHAPTER_HADITHS
        found: dict[str, list[tuple[int, int]]] = {}
        for book, chapter, count in idx.matches(query, size):
            found.setdefault(book, []).append((chapter, count))
        last = idx.last_numbers()
        for key, chapters in sorted(found.items(), key=lambda kv: -sum(c for _, c in kv[1])):
            if key in named:
                continue
            best = chapters[: defaults.OPENHADITH_SEARCH_CHAPTERS]
            where = "، ".join(chapter_title(ch, size, last[key]) for ch, _ in best)
            total = sum(c for _, c in chapters)
            items.append(_listing(BY_KEY[key], f"نتائج داخل الكتاب: {total} · {where}"))
        return SearchResult(tuple(items), None)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        path = unquote(parts.path)
        if parts.scheme != "https" or port is not None or (parts.hostname or "").lower() != "github.com":
            return None
        if not path.startswith(_REPO_PATH):
            return None
        segments = path[len(_REPO_PATH) :].split("/")
        if len(segments) < 3 or segments[0] not in ("tree", "blob"):
            return None
        return next((b.key for b in BOOKS if b.folder == segments[2]), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "Open Hadith Data does not change")

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(_book(source_key))
        if self._index is not None:
            self._index.start()  # no-op once built: the book is about to be opened
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="rtl")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        book = _book(source_key)
        unit = UnitMeta(source_key=book.key, title=book.title, unit_type="one_shot", availability="available")
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    # ---- book file -------------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        book = _book(unit_key)
        self._idx().ensure()
        return FileRef(url=_tree_url(book), format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        """Built from the local index; no request."""
        if ref.format != "epub":
            raise SourceError("capability", "hadith books are read as EPUB")
        key = self.resolve_url(ref.url)
        if key is None or ref.url != _tree_url(BY_KEY[key]):
            raise SourceError("forbidden_host", "not a book of the pinned commit")
        book = BY_KEY[key]
        idx = self._idx()
        idx.ensure()
        try:
            size = build_epub(
                dest,
                idx.hadiths(book.key),
                size=defaults.OPENHADITH_CHAPTER_HADITHS,
                title=book.title,
                author=book.author,
                identifier=book.key,
                source_url=ref.url,
            )
            if size > max_bytes:
                raise SourceError("too_large", "the book exceeds the size cap")
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Open Hadith Data has no covers")

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "hadith books are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "hadith books are read as EPUB, not as page images")
