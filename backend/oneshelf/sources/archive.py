"""Internet Archive (أرشيف الإنترنت): openly licensed and public-domain texts, Arabic first.

Public JSON APIs only (advancedsearch, metadata, download), through the injected ``HttpClientLike`` (egress
policy, robots gate and governor sit below it). Only items whose uploader declared an open licence or the
public-domain mark are listed, lending-library collections are excluded, and the filter is re-checked on every
metadata read so a pasted link cannot bypass it. docs/source-ledger/archive.md, plan P2b-1.
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlsplit

from oneshelf.core.imagecheck import check_image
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

ORIGIN = "https://archive.org"
_HOST = "archive.org"
_PAGE_HOSTS = frozenset({"archive.org", "www.archive.org"})
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_DETAILS = re.compile(r"^/details/([^/]+)")
_WS = re.compile(r"\s+")
# A catalogue id used as a title (scanned manuscripts such as "btv1b110007497"): letters and 5+ digits, no space
_ID_TITLE = re.compile(r"^(?=.*[A-Za-z])(?=(?:.*\d){5})[A-Za-z0-9]+$")
_RECHECK_S = 600.0
_CACHE_TTL_S = 300.0
_CACHE_MAX = 32
_MAX_TERMS = 20
_MAX_TERM_LEN = 100
_DESC_MAX = 2000
_PDF_FORMATS = frozenset({"Text PDF", "Image Container PDF"})
_FIELDS = ("identifier", "title", "creator", "language", "licenseurl", "description")
_CODE_TO_LANG = {v: k for k, v in defaults.ARCHIVE_LANGUAGES.items()}
_ARABIC = frozenset({"ar", "ara", "arabic"})
_PDF_MAGIC = b"%PDF-"


def _check_key(key: str) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise SourceError("not_found", "not an Internet Archive identifier")
    return key


def _as_list(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return [x for x in v if isinstance(x, str)]
    return []


def _html_text(raw: Any) -> str | None:
    parts = _as_list(raw)
    if not parts:
        return None
    doc = h.parse("<div>" + " ".join(parts) + "</div>")
    root = doc.css_first("div")
    txt = _WS.sub(" ", root.text(separator=" ", strip=False).replace("\xa0", " ")).strip() if root else ""
    return txt[:_DESC_MAX] or None


def _languages(raw: Any) -> tuple[tuple[str, ...], bool]:
    """(profile-style language codes known to us, is Arabic)."""
    vals = [v.strip().lower() for v in _as_list(raw)]
    codes: list[str] = []
    for v in vals:
        code = _CODE_TO_LANG.get(v) or (v if v in defaults.ARCHIVE_LANGUAGES else None)
        if code and code not in codes:
            codes.append(code)
    return tuple(codes), any(v in _ARABIC for v in vals)


def _lucene_terms(query: str) -> str | None:
    """Every word becomes a quoted literal: quotes inside a quoted term are the only syntax, so they and
    backslashes are dropped; ``:`` ``*`` ``(`` and the words AND/OR/NOT lose all meaning inside quotes."""
    words = [w.replace('"', "").replace("\\", "") for w in query.split()]
    terms = [f'"{w[:_MAX_TERM_LEN]}"' for w in words if w][:_MAX_TERMS]
    return "(" + " AND ".join(terms) + ")" if terms else None


def _licence_clause() -> str:
    lic = " OR ".join(f"licenseurl:*{p}*" for p in defaults.ARCHIVE_LICENSE_PATTERNS)
    excl = " OR ".join(defaults.ARCHIVE_EXCLUDED_COLLECTIONS)
    return f" AND mediatype:texts AND ({lic}) AND NOT collection:({excl})"


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.ARCHIVE_HOSTS, defaults.ARCHIVE_CLASSES)


class ArchiveAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self.info = SourceInfo(
            id="archive",
            name="Internet Archive",
            kinds=("book",),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "book_file", "latest"}),
            homepage_url="https://archive.org/",
            attribution="Internet Archive — items with an open licence or the public-domain mark",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["archive"],
            rating_scheme=None,
            book_format="pdf",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self._cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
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
            raise ValueError("Internet Archive has no settings")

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
            raise SourceError("unavailable", "Internet Archive has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Internet Archive unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    # ---- search ----------------------------------------------------------------------------
    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        terms = _lucene_terms(query)
        if terms is None or page < 1 or page > defaults.ARCHIVE_MAX_PAGE:
            return SearchResult((), None)
        codes: list[str] = []
        for lang in languages:
            code = defaults.ARCHIVE_LANGUAGES.get(lang.lower().split("-", 1)[0])
            if code and code not in codes:
                codes.append(code)
        q = terms + _licence_clause()
        if codes:
            q += f" AND language:({' OR '.join(codes)})"
        return self._advanced(
            q, "", defaults.ARCHIVE_SEARCH_ROWS, page, defaults.ARCHIVE_MAX_PAGE, Priority.INTERACTIVE
        )

    def _advanced(
        self, q: str, extra: str, rows: int, page: int, max_page: int, priority: Priority | Ticket
    ) -> SearchResult:
        """One advancedsearch request; ``extra`` is appended to the parameters (the latest list's sort)."""
        fl = "".join(f"&fl[]={f}" for f in _FIELDS)
        url = f"{ORIGIN}/advancedsearch.php?q={quote(q, safe='')}{fl}{extra}&rows={rows}&page={page}&output=json"
        data = self._call(lambda c: c.get_json(url, priority=priority))
        resp = data.get("response") if isinstance(data, dict) else None
        if not isinstance(resp, dict) or not isinstance(resp.get("docs"), list):
            raise SourceError("parse_error", "unexpected advancedsearch answer")
        items: list[Listing] = []
        for doc in resp["docs"]:
            if isinstance(doc, dict):
                item = self._listing(doc)
                if item is not None:
                    items.append(item)
        total = resp.get("numFound")
        more = isinstance(total, int) and page * rows < total and page < max_page
        return SearchResult(tuple(items), page + 1 if more else None)

    @staticmethod
    def _listing(doc: Mapping[str, Any]) -> Listing | None:
        ident = doc.get("identifier")
        titles = _as_list(doc.get("title"))
        if not isinstance(ident, str) or not _KEY.fullmatch(ident) or not titles:
            return None
        title = titles[0].strip()
        if title.casefold() == ident.casefold() or _ID_TITLE.fullmatch(title):
            return None  # no human title to show; the advancedsearch fields have no other title
        codes, _ = _languages(doc.get("language"))
        creators = _as_list(doc.get("creator"))
        return Listing(
            source_key=ident,
            title=title,
            description=_html_text(doc.get("description")),
            creator=", ".join(creators) or None,
            content_type="book",
            original_language=codes[0] if codes else None,
            languages=codes,
            cover_url=f"{ORIGIN}/services/img/{ident}",
            source_url=f"{ORIGIN}/details/{ident}",
        )

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """The search's licence, media-type and collection filters with no query text, in the source's two
        languages, newest public first."""
        if not 1 <= page <= defaults.LATEST_MAX_PAGE:
            return SearchResult((), None)
        langs = " OR ".join(defaults.ARCHIVE_LATEST_LANGUAGES)  # Arabic first (owner, 2026-12-23)
        q = _licence_clause().removeprefix(" AND ") + f" AND language:({langs})"
        if defaults.ARCHIVE_LATEST_EXCLUDE_TITLES:
            q += f" AND -title:({' OR '.join(defaults.ARCHIVE_LATEST_EXCLUDE_TITLES)})"
        sort = f"&sort[]={quote(defaults.ARCHIVE_LATEST_SORT, safe='')}"
        return self._advanced(
            q, sort, defaults.LATEST_ROW_LIMIT, page, defaults.LATEST_MAX_PAGE, ticket or Priority.INTERACTIVE
        )

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in _PAGE_HOSTS or port is not None:
            return None
        m = _DETAILS.match(unquote(parts.path))
        return m.group(1) if m and _KEY.fullmatch(m.group(1)) else None

    # ---- metadata (licence re-checked here) ------------------------------------------------
    @staticmethod
    def _openly_licensed(md: Mapping[str, Any]) -> bool:
        if str(md.get("access-restricted-item", "")).lower() == "true":
            return False
        if set(_as_list(md.get("collection"))) & set(defaults.ARCHIVE_EXCLUDED_COLLECTIONS):
            return False
        lic = " ".join(_as_list(md.get("licenseurl"))).lower()
        return any(p in lic for p in defaults.ARCHIVE_LICENSE_PATTERNS)

    def _item(self, key: str, priority: Priority | Ticket) -> dict[str, Any]:
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None and self._clock() - hit[0] <= _CACHE_TTL_S:
                return hit[1]
        data = self._call(lambda c: c.get_json(f"{ORIGIN}/metadata/{key}", priority=priority))
        md = data.get("metadata") if isinstance(data, dict) else None
        if not isinstance(md, dict) or not md or not self._openly_licensed(md):
            raise SourceError("not_found", "no such openly licensed item")
        if not _as_list(md.get("title")):
            raise SourceError("parse_error", "item without a title")
        with self._lock:
            self._cache[key] = (self._clock(), data)
            self._cache.move_to_end(key)
            while len(self._cache) > _CACHE_MAX:
                self._cache.popitem(last=False)
        return data

    def get_work(self, source_key: str) -> WorkMeta:
        key = _check_key(source_key)
        md = self._item(key, Priority.INTERACTIVE)["metadata"]
        codes, arabic = _languages(md.get("language"))
        creators = _as_list(md.get("creator"))
        return WorkMeta(
            source_key=key,
            title=_as_list(md.get("title"))[0],
            description=_html_text(md.get("description")),
            creator=", ".join(creators) or None,
            content_type="book",
            original_language=codes[0] if codes else None,
            languages=codes,
            cover_url=f"{ORIGIN}/services/img/{key}",
            source_url=f"{ORIGIN}/details/{key}",
            reading_direction="rtl" if arabic else ("ltr" if codes else "auto"),
        )

    # ---- catalogue / file ------------------------------------------------------------------
    @staticmethod
    def _pdf_name(files: Any) -> str | None:
        """Original beats derivative, a text PDF beats an image-container one; first listed wins a tie."""
        best: tuple[int, int, str] | None = None
        for f in files if isinstance(files, list) else []:
            if not isinstance(f, dict) or not isinstance(f.get("name"), str):
                continue
            name = f["name"]
            if not (name.lower().endswith(".pdf") or f.get("format") in _PDF_FORMATS):
                continue
            rank = (0 if f.get("source") == "original" else 1, 0 if f.get("format") == "Text PDF" else 1)
            if best is None or rank < best[:2]:
                best = (*rank, name)
        return best[2] if best else None

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        key = _check_key(source_key)
        data = self._item(key, ticket or Priority.INTERACTIVE)
        md = data["metadata"]
        has_pdf = self._pdf_name(data.get("files")) is not None
        date = md.get("date")
        unit = UnitMeta(
            source_key=key,
            title=_as_list(md.get("title"))[0],
            unit_type="one_shot",
            published_at=date if isinstance(date, str) else None,
            availability="available" if has_pdf else "external",
            external_url=None if has_pdf else f"{ORIGIN}/details/{key}",
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        key = _check_key(unit_key)
        name = self._pdf_name(self._item(key, ticket or Priority.INTERACTIVE).get("files"))
        if name is None:
            raise SourceError("capability", "this item has no PDF file")
        return FileRef(url=f"{ORIGIN}/download/{key}/{quote(name)}", format="pdf")

    @staticmethod
    def _download_path_ok(parts: Any) -> bool:
        if parts.scheme != "https" or parts.hostname != _HOST or parts.port is not None or parts.query:
            return False
        segs = unquote(parts.path).split("/")
        # ['', 'download', id, file...]
        return (
            len(segs) >= 4
            and segs[:2] == ["", "download"]
            and bool(_KEY.fullmatch(segs[2]))
            and all(s not in ("", ".", "..") for s in segs[3:])
            and segs[-1].lower().endswith(".pdf")
        )

    def fetch_book(
        self,
        ref: FileRef,
        dest: Path,
        *,
        max_bytes: int,
        ticket: Ticket,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> int:
        if ref.format != "pdf":
            raise SourceError("capability", "Internet Archive items are read as PDF")
        try:
            parts = urlsplit(ref.url)
            ok = self._download_path_ok(parts)
        except ValueError:
            ok = False
        if not ok:
            raise SourceError("forbidden_host", "not an archive.org download link")
        cap = min(max_bytes, defaults.PDF_MAX_BYTES)
        progress = on_progress or self.book_progress
        try:
            size = int(
                self._call(
                    lambda c: c.download(ref.url, dest, priority=ticket, max_bytes=cap, on_progress=progress)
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
        clean = h.clean_url(url, ORIGIN + "/", (_HOST,))
        if clean is None or not urlsplit(clean).path.startswith("/services/img/"):
            raise SourceError("forbidden_host", "cover is not an archive.org item image")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        if len(res.data) <= defaults.ARCHIVE_PLACEHOLDER_MAX_BYTES:
            try:
                info = check_image(res.data, max_bytes=defaults.COVER_MAX_BYTES)
            except SourceError:
                info = None
            if info is not None and (info.width, info.height) == defaults.ARCHIVE_PLACEHOLDER_SIZE:
                raise SourceError("not_found", "archive.org answered its logo: the item has no thumbnail")
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Internet Archive items are read as PDF, not page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Internet Archive items are read as PDF, not page images")
