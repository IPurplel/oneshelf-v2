"""حكايات ض · DADD (DADD Initiative e.V.): illustrated children's stories as PDF, CC BY-SA 4.0 / BY-NC-SA 4.0.

The whole catalogue is two static data files on ``dadd-initiative.org`` (``site`` class), each
``window.DADD_STORIES_N={JSON};``. The text after ``=`` is parsed as JSON and never executed; it is kept in
memory for ``DADD_CATALOG_TTL_S``. Collection 1 is translated stories (Arabic and English PDFs; the German ones
are not offered), collection 2 original Arabic stories (the reading PDF, not the print one). PDFs and covers are
on an Azure blob host (``files`` class). A work is a story (``{collection}-{id}``), with one unit per language
(``{collection}-{id}-{ar|en}``). Ledger: ``docs/source-ledger/dadd.md``.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote, urlsplit

from oneshelf.core.text import normalize_key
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
    Priority,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

log = logging.getLogger("oneshelf.dadd")

ORIGIN = "https://dadd-initiative.org"
_FILES_HOST = "daddwebmedia.blob.core.windows.net"
_JS = "application/javascript"
_RECHECK_S = 600.0
_PDF_MAGIC = b"%PDF-"
_KEY = re.compile(r"[12]-\d{3}")
_UNIT = re.compile(r"([12]-\d{3})-(ar|en)")
_FILE_PATH = re.compile(r"/library/dadd-stories-([12])/(\d{3})-[^/]+/[^/]+\.(pdf|webp)")
# the data file's name for each language's PDF, per collection
_PDF_FIELDS = {1: (("ar", "arabic"), ("en", "english")), 2: (("ar", "reading"),)}


def _collection_url(n: int) -> str:
    return f"{ORIGIN}/library/dadd-stories-{n}/"


def _data_url(n: int) -> str:
    return f"{ORIGIN}/assets/js/stories{n}-data.js"


def _file_url(url: object, ext: str) -> re.Match[str] | None:
    """``url`` when it is exactly a story file on the DADD blob host: https, no credentials, port, query or
    fragment, ``/library/dadd-stories-N/NNN-name/file.ext`` with no encoded separator or dot segment."""
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or parts.netloc != _FILES_HOST or "?" in url or "#" in url:
        return None
    m = _FILE_PATH.fullmatch(parts.path)
    if m is None or m.group(3) != ext:
        return None
    for segment in parts.path.split("/")[1:]:
        plain = unquote(segment)
        if plain in (".", "..") or "/" in plain or "\\" in plain:
            return None
    return m


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


@dataclass(frozen=True)
class _Story:
    key: str
    collection: int
    title: str
    author: str | None
    description: str
    cover_url: str | None
    pdfs: Mapping[str, str]  # language -> URL, Arabic first
    haystack: str


def _story(collection: int, raw: object) -> _Story | None:
    """One entry of the data file, or None when it is unusable or not openly licensed."""
    if not isinstance(raw, dict):
        return None
    number, title = raw.get("id"), _text(raw.get("title_ar"))
    if not isinstance(number, int) or isinstance(number, bool) or not 0 < number < 1000 or not title:
        return None
    licence = _text(raw.get("license"))
    if not licence and collection == 2:
        licence = defaults.DADD_COLLECTION2_LICENSE
    if licence not in defaults.DADD_LICENSES:
        return None

    def own(url: object, ext: str) -> bool:
        """A file in this story's own folder, so it cannot carry another story's licence and credits."""
        m = _file_url(url, ext)
        return m is not None and (int(m.group(1)), int(m.group(2))) == (collection, number)

    files = raw.get("pdfs")
    pdfs: dict[str, str] = {}
    for lang, field in _PDF_FIELDS[collection]:
        entry = files.get(field) if isinstance(files, dict) else None
        url = entry.get("url") if isinstance(entry, dict) else None
        if own(url, "pdf"):
            pdfs[lang] = str(url)
    if not pdfs:
        return None
    cover = raw.get("cover")
    cover_url = None
    if isinstance(cover, dict):
        for field in ("url_small", "url"):
            if own(cover.get(field), "webp"):
                cover_url = str(cover[field])
                break
    who = raw.get("contributors")
    who = who if isinstance(who, dict) else {}
    author = _text(who.get("author"))
    # CC attribution: name the people the data names
    credits = " · ".join(
        f"{label}: {name}"
        for field, label in (("author", "تأليف"), ("illustrator", "رسوم"), ("translator", "ترجمة"))
        if (name := _text(who.get(field)))
    )
    summary, age, category = (_text(raw.get(k)) for k in ("summary_ar", "age_range", "category"))
    about = " · ".join(x for x in (age, category, licence) if x)
    description = "\n\n".join(x for x in (summary, credits, about) if x)
    return _Story(
        key=f"{collection}-{number:03d}",
        collection=collection,
        title=title,
        author=author or None,
        description=description,
        cover_url=cover_url,
        pdfs=pdfs,
        haystack=normalize_key(" ".join((title, summary, category, *map(_text, who.values())))),
    )


def _parse(collection: int, body: str) -> list[_Story]:
    bad = SourceError("parse_error", f"not the DADD stories{collection} data file")
    head = re.match(rf"\ufeff?\s*window\.DADD_STORIES_{collection}\s*=\s*", body)
    if head is None:
        raise bad
    try:
        data, end = json.JSONDecoder().raw_decode(body, head.end())
    except (ValueError, RecursionError):
        raise bad from None
    stories = data.get("stories") if isinstance(data, dict) else None
    if body[end:].strip() not in ("", ";") or not isinstance(stories, list):
        raise bad
    out = [s for s in (_story(collection, r) for r in stories) if s is not None]
    if not out:
        raise bad
    return out


def _listing(s: _Story) -> Listing:
    return Listing(
        source_key=s.key,
        title=s.title,
        description=s.description,
        creator=s.author,
        content_type="book",
        original_language="ar" if s.collection == 2 else None,  # collection 1 is translated
        languages=tuple(s.pdfs),
        cover_url=s.cover_url,
        source_url=_collection_url(s.collection),
    )


class DaddAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.DADD_HOSTS, defaults.DADD_CLASSES
        )
        self.info = SourceInfo(
            id="dadd",
            name="حكايات ض · DADD",
            kinds=("book",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url=f"{ORIGIN}/library/",
            attribution="DADD Initiative e.V. — CC BY-SA 4.0 / CC BY-NC-SA 4.0 per story",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["dadd"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._catalog: dict[str, _Story] = {}
        self._expires = 0.0
        self._lock = threading.Lock()
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("DADD has no settings")

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        if self._down is not None:
            return ("unavailable", self._down[0])
        return ("ok", None)

    def _call(self, fn: Callable[[HttpClientLike], Any]) -> Any:
        """Transport failures mark the source down; while down nothing is sent until ``_RECHECK_S`` passed."""
        http = self._http
        if http is None:
            raise SourceError("unavailable", "DADD has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"DADD unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    # ---- catalogue -------------------------------------------------------------------------
    def _stories(self, ticket: Ticket | Priority) -> dict[str, _Story]:
        """Both data files, single-flight. While a refresh runs, and after one that failed, the old copy
        serves. An unusable file leaves the other collection (and keeps its own old entries)."""
        if not self._lock.acquire(blocking=not self._catalog):
            return self._catalog
        try:
            if self._catalog and self._clock() < self._expires:
                return self._catalog
            try:
                fresh: dict[str, _Story] = {}
                unusable: SourceError | None = None
                for n in (1, 2):
                    url = _data_url(n)
                    body = self._call(
                        lambda c, url=url: c.get_text(url, priority=ticket, accept=_JS)  # type: ignore[misc]
                    )
                    try:
                        stories = _parse(n, body)
                    except SourceError as e:
                        log.warning("DADD: %s", e)
                        unusable = e
                        stories = [s for s in self._catalog.values() if s.collection == n]
                    fresh.update((s.key, s) for s in stories)
                if unusable is not None and not fresh:
                    raise unusable
            except SourceError:
                if not self._catalog:
                    raise
                self._expires = self._clock() + _RECHECK_S
                return self._catalog
            self._catalog = fresh
            self._expires = self._clock() + (defaults.DADD_CATALOG_TTL_S if unusable is None else _RECHECK_S)
            return fresh
        finally:
            self._lock.release()

    def _get(self, key: str, ticket: Ticket | Priority) -> _Story:
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise SourceError("not_found", "not a DADD story key")
        story = self._stories(ticket).get(key)
        if story is None:
            raise SourceError("not_found", "no such story")
        return story

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = normalize_key(query).split()
        wanted = {x.lower().split("-")[0] for x in languages}
        if not words or page < 1:
            return SearchResult((), None)
        hits = [
            s
            for s in self._stories(Priority.INTERACTIVE).values()
            if all(w in s.haystack for w in words) and (not wanted or wanted & set(s.pdfs))
        ]
        size = defaults.DADD_SEARCH_PAGE_SIZE
        end = page * size
        return SearchResult(
            tuple(_listing(s) for s in hits[end - size : end]), page + 1 if end < len(hits) else None
        )

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The catalogue in memory, no further request. The data has no dates, so the order is the data files'
        own: collection 2 (original Arabic stories, the later collection) first, then collection 1."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        stories = self._stories(ticket or Priority.INTERACTIVE).values()
        ordered = [s for s in stories if s.collection == 2] + [s for s in stories if s.collection == 1]
        size = defaults.LATEST_ROW_LIMIT
        more = page < defaults.LATEST_MAX_PAGE and len(ordered) > page * size
        return SearchResult(
            tuple(_listing(s) for s in ordered[(page - 1) * size : page * size]), page + 1 if more else None
        )

    def resolve_url(self, url: str) -> str | None:
        """A pasted story file link (stories have no page of their own)."""
        clean = url.strip()
        m = _file_url(clean, "pdf") or _file_url(clean, "webp")
        return f"{m.group(1)}-{m.group(2)}" if m else None

    def get_work(self, source_key: str) -> WorkMeta:
        lst = _listing(self._get(source_key, Priority.INTERACTIVE))
        # "auto": the reader turns an Arabic PDF track right-to-left and leaves the English one left-to-right
        return WorkMeta(**{f: getattr(lst, f) for f in lst.__dataclass_fields__}, reading_direction="auto")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        story = self._get(source_key, ticket or Priority.INTERACTIVE)
        units: tuple[UnitMeta, ...] = ()
        if language in story.pdfs:
            units = (
                UnitMeta(
                    source_key=f"{story.key}-{language}",
                    title=story.title,
                    unit_type="one_shot",
                    availability="available",
                ),
            )
        if progress is not None and units:
            progress(units)
        return CatalogResult(units, complete=True)

    # ---- the PDF and the cover -------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        m = _UNIT.fullmatch(unit_key) if isinstance(unit_key, str) else None
        if m is None:
            raise SourceError("not_found", "not a DADD unit key")
        url = self._get(m.group(1), ticket or Priority.INTERACTIVE).pdfs.get(m.group(2))
        if url is None:
            raise SourceError("not_found", "the story has no PDF in this language")
        return FileRef(url=url, format="pdf")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "DADD only serves PDF")
        if _file_url(ref.url, "pdf") is None:
            raise SourceError("forbidden_host", "not a DADD story PDF link")
        cap = min(max_bytes, defaults.PDF_MAX_BYTES)
        try:
            size = int(
                self._call(
                    lambda c: c.download(
                        ref.url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                    )
                )
            )
            with dest.open("rb") as f:
                head = f.read(5)
        except SourceError as e:
            if e.code != "preempted":  # a preempted download keeps its partial file for the Range resume
                dest.unlink(missing_ok=True)
            raise
        if head != _PDF_MAGIC:
            dest.unlink(missing_ok=True)
            raise SourceError("unavailable", "the download was not a PDF")
        return size

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        if _file_url(url, "webp") is None:
            raise SourceError("forbidden_host", "cover is not a DADD story cover")
        res = self._call(lambda c: c.get_bytes(url, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "DADD is read as a PDF, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "DADD is read as a PDF, not as page images")
