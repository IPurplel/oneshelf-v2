"""FakeAdapter: id `fake`, every capability, no network (CONTRACT FILE; docs/plan/phase-1.md 4.4).

Test hooks: speed (``latency_s`` spent while holding a real Governor slot), ordering (``calls``, ``started``,
``executed``), failure (``fail_next``, ``fail_catalog_after``, ``offline``, ``set_status``) and download
control (``hold_download`` / ``release_download``, progress via ``book_progress``).
"""

from __future__ import annotations

import re
import threading
import time
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

import httpx
from PIL import Image, ImageDraw, ImageFont

from oneshelf.core import clock
from oneshelf.core.text import normalize_key
from oneshelf.reader.pdf_types import FAKE_PDF_PAGE_SIZES
from oneshelf.settings import defaults
from oneshelf.sources.access import AccessLevel, capabilities_for, parse_access, unit_availability
from oneshelf.sources.base import (
    Capability,
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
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
from oneshelf.sources.governor import Governor

_HOST = "fake.test"
_PAGE_SIZE = 2
_URL_RE = re.compile(r"^https://fake\.test/works/([A-Za-z0-9_-]+)/?$")


@dataclass(frozen=True)
class _Work:
    key: str
    title: str
    alts: tuple[str, ...]
    content_type: str
    languages: tuple[str, ...]
    original_language: str
    rating: str | None


_WORKS: tuple[_Work, ...] = (
    _Work("fake-manga", "Fake Manga", ("مانغا تجريبية",), "manga", ("ar", "en"), "ja", "safe"),
    _Work("fake-ecchi", "Fake Ecchi", (), "manga", ("en",), "ja", "erotica"),
    _Work("fake-book", "A Fake Book", (), "book", ("en",), "en", None),
    _Work("fake-kitab", "كتاب تجريبي", (), "book", ("ar",), "ar", None),
    _Work("fake-long", "Fake Long Series", (), "manga", ("ar",), "ja", "safe"),
    _Work("fake-pdf", "كتاب PDF تجريبي", (), "book", ("ar",), "ar", None),
)
_BY_KEY = {w.key: w for w in _WORKS}

_LONG_COUNT = 120
_LONG_BATCHES = (50, 50, 20)


def _chapter(key: str, number: str, groups: tuple[str, ...] = (), **kw: Any) -> UnitMeta:
    return UnitMeta(
        source_key=key,
        title=f"Chapter {number}",
        number=number,
        groups=groups,
        availability=kw.pop("availability", "available"),
        published_at=kw.pop("published_at", "2026-01-01T00:00:00.000Z"),
        **kw,
    )


def _units_for(key: str) -> tuple[UnitMeta, ...]:
    if key == "fake-manga":
        return (
            _chapter("fm-1", "1", ("Group A",)),
            _chapter("fm-2a", "2", ("Group A",)),
            _chapter("fm-2b", "2", ("Group B",)),
            _chapter(
                "fm-3", "3", availability="external", external_url="https://publisher.test/fake-manga/3"
            ),
            _chapter("fm-4", "4", ("Group A",)),
        )
    if key == "fake-ecchi":
        return (_chapter("fe-1", "1"),)
    if key == "fake-long":
        return tuple(_chapter(f"fl-{n}", str(n)) for n in range(1, _LONG_COUNT + 1))
    one = {"fake-book": "fb-1", "fake-kitab": "fk-1", "fake-pdf": "fp-1"}[key]
    return (
        UnitMeta(source_key=one, title=_BY_KEY[key].title, unit_type="one_shot", availability="available"),
    )


def _page_count(unit_key: str) -> int | None:
    if unit_key in ("fm-1", "fm-2a", "fm-2b", "fm-4") or unit_key.startswith("fl-"):
        return 6
    if unit_key == "fe-1":
        return 3
    return None  # not a pages unit (external chapter, books)


# ---- generated content (memoised so generation never shows in speed tests) --------------------------------
@cache
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


@cache
def _page_png(unit_key: str, index: int) -> bytes:
    img = Image.new("RGB", (600, 900), (236, 232, 220))
    d = ImageDraw.Draw(img)
    d.rectangle((20, 20, 579, 879), outline=(40, 60, 50), width=6)
    d.text((60, 300), unit_key, fill=(30, 50, 40), font=_font(64))
    d.text((60, 420), f"page {index + 1}", fill=(30, 50, 40), font=_font(64))
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


@cache
def _cover_png(url: str) -> bytes:
    img = Image.new("RGB", (200, 300), (60, 90, 80))
    ImageDraw.Draw(img).text((16, 16), url.rsplit("/", 1)[-1][:18], fill=(240, 236, 224), font=_font(18))
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


@cache
def _epub(title: str, language: str, rtl: bool, spine_count: int) -> bytes:
    pic = BytesIO()
    Image.new("RGB", (40, 40), (90, 120, 110)).save(pic, "PNG")
    chapters = [f"chapter{i}.xhtml" for i in range(1, spine_count + 1)]
    manifest = "".join(
        f'<item id="c{i}" href="{c}" media-type="application/xhtml+xml"/>' for i, c in enumerate(chapters, 1)
    )
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(1, spine_count + 1))
    direction = ' page-progression-direction="rtl"' if rtl else ""
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:uuid:fake-{zlib.crc32(title.encode())}</dc:identifier>'
        f"<dc:title>{title}</dc:title><dc:language>{language}</dc:language></metadata>"
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        f'{manifest}<item id="pic" href="images/pic.png" media-type="image/png"/></manifest>'
        f"<spine{direction}>{spine}</spine></package>"
    )
    toc = "".join(f'<li><a href="{c}">Part {i}</a></li>' for i, c in enumerate(chapters, 1))
    nav = (
        '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head><body>'
        f'<nav epub:type="toc"><ol>{toc}</ol></nav></body></html>'
    )
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "</rootfiles></container>",
            compress_type=zipfile.ZIP_DEFLATED,
        )
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        for i, c in enumerate(chapters, 1):
            img = '<p><img src="images/pic.png" alt=""/></p>' if i == 1 else ""
            body = (
                '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
                f"<head><title>Part {i}</title></head><body><h1>Part {i}</h1><p>{title}, part {i}.</p>{img}</body></html>"
            )
            z.writestr(f"OEBPS/{c}", body, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/images/pic.png", pic.getvalue(), compress_type=zipfile.ZIP_STORED)
    return buf.getvalue()


@cache
def _pdf() -> bytes:
    pages = []
    for i, size in enumerate(FAKE_PDF_PAGE_SIZES, 1):
        img = Image.new("RGB", size, (245, 240, 228))
        ImageDraw.Draw(img).text((20, 20), f"PDF {i}", fill=(20, 20, 20), font=_font(40))
        pages.append(img)
    buf = BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], resolution=72.0)
    return buf.getvalue()


class _EventMap:
    """started[(method, unit_key, index)] -> threading.Event, created on demand."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[tuple[str, str, int | None], threading.Event] = {}

    def __getitem__(self, key: tuple[str, str, int | None]) -> threading.Event:
        with self._lock:
            return self._events.setdefault(key, threading.Event())


def _default_classes() -> tuple[HostClass, ...]:
    return tuple(
        HostClass(
            name,
            (_HOST,),
            rate_per_s=float(c["rate_per_s"]),  # type: ignore[arg-type]
            burst=int(c["burst"]),  # type: ignore[call-overload]
            concurrency=int(c["concurrency"]),  # type: ignore[call-overload]
        )
        for name, c in defaults.FAKE_CLASSES.items()
    )


class FakeAdapter:
    def __init__(
        self,
        latency_s: float = 0.0,
        host_classes: Sequence[HostClass] | None = None,
        *,
        catalog_latency_s: float = 0.0,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        access_levels: bool = False,
    ) -> None:
        """``access_levels=True`` (tests only): the fake takes an ``access`` setting like WEBTOON/Tapas, so access
        changes can be tested without a real adapter. Default level ``read``."""
        self._access_levels = access_levels
        self._access: AccessLevel = "read"
        self.info = SourceInfo(
            id="fake",
            name="Fake Source",
            kinds=("manga", "book"),
            languages=("ar", "en"),
            capabilities=frozenset({"search", "work", "catalog", "pages", "book_file", "latest"}),
            homepage_url="https://fake.test/",
            attribution="Fake Source",
            default_settings={"access": "read"} if access_levels else {},
            rating_scheme="mangadex",
            progressive_catalog=True,
            access_levels=("link", "catalog", "read") if access_levels else (),
        )
        self.host_classes: tuple[HostClass, ...] = tuple(host_classes) if host_classes else _default_classes()
        self.latency_s = latency_s
        self.catalog_latency_s = catalog_latency_s
        self._sleep = sleep
        self._gov = Governor(self.host_classes, clock=clock_fn, sleep=sleep)
        self._lock = threading.Lock()
        self.calls: list[tuple[str, str, int | None, Priority]] = []
        self.executed: list[tuple[str, str, int | None]] = []
        self.started = _EventMap()
        self.search_calls: list[dict[str, Any]] = []
        self.book_progress: Callable[[int, int | None], None] | None = None
        self._failures: dict[str, SourceError] = {}
        self._offline = False
        self._status: tuple[Literal["ok", "unavailable"], str | None] = ("ok", None)
        self._fail_catalog_after: int | None = None
        self._hold = False
        self._release = threading.Event()
        self.download_held = threading.Event()

    # ---- test hooks ------------------------------------------------------------------------
    def fail_next(self, method: str, error: SourceError) -> None:
        with self._lock:
            self._failures[method] = error

    def fail_catalog_after(self, n: int | None) -> None:
        self._fail_catalog_after = n

    def offline(self) -> None:
        self._offline = True

    def online(self) -> None:
        self._offline = False

    def set_status(self, status: Literal["ok", "unavailable"], detail: str | None = None) -> None:
        self._status = (status, detail)

    def hold_download(self) -> None:
        self._release.clear()
        self._hold = True

    def release_download(self) -> None:
        self._hold = False
        self._release.set()
        self.download_held.clear()

    # ---- plumbing --------------------------------------------------------------------------
    def _enter(
        self, method: str, unit_key: str = "", index: int | None = None, ticket: Ticket | None = None
    ) -> None:
        prio = ticket.priority if ticket is not None else Priority.INTERACTIVE
        with self._lock:
            self.calls.append((method, unit_key, index, prio))
            failure = self._failures.pop(method, None)
        if self._offline or self._status[0] == "unavailable":
            raise SourceError("unavailable", self._status[1] or "offline")
        if failure is not None:
            raise failure

    def _fetch(self, method: str, unit_key: str, index: int | None, ticket: Ticket) -> Any:
        """Governor slot + latency; every fetch holds its slot while the fake latency elapses."""
        self._enter(method, unit_key, index, ticket)
        url = httpx.URL(f"https://{_HOST}/{method}/{unit_key}/{'' if index is None else index}")
        slot = self._gov.slot(url, ticket)
        return _Fetch(self, method, unit_key, index, slot)

    def configure(self, settings: Mapping[str, Any]) -> None:
        if not self._access_levels:
            if settings:
                raise ValueError(f"unknown settings: {sorted(settings)}")
            return
        extra = sorted(set(settings) - {"access"})
        if extra:
            raise ValueError(f"unknown settings: {extra}")
        level = parse_access(settings, "read")
        caps: frozenset[Capability] = capabilities_for(level, has_search=True) | {"book_file", "latest"}
        self._access = level
        self.info = replace(self.info, capabilities=caps)

    def close(self) -> None:
        return None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        return self._status

    # ---- data ------------------------------------------------------------------------------
    def _listing(self, w: _Work) -> Listing:
        return Listing(
            source_key=w.key,
            title=w.title,
            alt_titles=w.alts,
            description=f"{w.title} (generated test data).",
            creator="Fake Author",
            content_type=w.content_type,
            original_language=w.original_language,
            languages=w.languages,
            cover_url=f"https://{_HOST}/covers/{w.key}.png",
            source_url=f"https://{_HOST}/works/{w.key}",
            content_rating=w.rating,
        )

    def search(
        self,
        query: str,
        page: int,
        *,
        languages: Sequence[str],
        content_ratings: Sequence[str] | None = None,
    ) -> SearchResult:
        with self._lock:
            self.search_calls.append(
                {
                    "query": query,
                    "page": page,
                    "languages": list(languages),
                    "content_ratings": None if content_ratings is None else list(content_ratings),
                }
            )
        self._enter("search")
        q = normalize_key(query)
        hits = [
            w
            for w in _WORKS
            if q in normalize_key(" ".join((w.title, *w.alts)))
            and (content_ratings is None or w.rating is None or w.rating in content_ratings)
        ]
        start = (page - 1) * _PAGE_SIZE
        items = tuple(self._listing(w) for w in hits[start : start + _PAGE_SIZE])
        return SearchResult(items, page + 1 if len(hits) > start + _PAGE_SIZE else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        """Newest first (reverse of ``_WORKS``), two per page, like ``search``."""
        self._enter("latest", "", None, ticket)
        works = list(reversed(_WORKS))
        start = (page - 1) * _PAGE_SIZE
        items = tuple(self._listing(w) for w in works[start : start + _PAGE_SIZE])
        return SearchResult(items, page + 1 if len(works) > start + _PAGE_SIZE else None)

    def get_work(self, source_key: str) -> WorkMeta:
        self._enter("get_work", source_key)
        w = _BY_KEY.get(source_key)
        if w is None:
            raise SourceError("not_found", source_key)
        base = self._listing(w)
        return WorkMeta(**{f: getattr(base, f) for f in base.__dataclass_fields__}, reading_direction="auto")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        self._enter("list_units", source_key, None, ticket)
        if source_key not in _BY_KEY:
            raise SourceError("not_found", source_key)
        units = _units_for(source_key)
        if self._access_levels:
            units = tuple(self._with_access(u) for u in units)
        if source_key != "fake-long" or progress is None:
            if source_key == "fake-long":
                return self._long(units, None)
            return CatalogResult(units, complete=True)
        return self._long(units, progress)

    def _with_access(self, u: UnitMeta) -> UnitMeta:
        """Access-level fake: a unit that is not already external follows ``unit_availability``."""
        if u.availability != "available":
            return u
        if unit_availability(self._access, locked=False) == "available":
            return u
        return replace(u, availability="external", external_url=f"https://{_HOST}/works/{u.source_key}")

    def _long(
        self, units: tuple[UnitMeta, ...], progress: Callable[[Sequence[UnitMeta]], bool] | None
    ) -> CatalogResult:
        """Batches of 50, 50, 20, newest first (like 3asq); the result is in reading order."""
        newest_first = list(reversed(units))
        seen: list[UnitMeta] = []
        pos = 0
        for n, size in enumerate(_LONG_BATCHES):
            if n and self.catalog_latency_s:
                self._sleep(self.catalog_latency_s)
            if self._fail_catalog_after is not None and n >= self._fail_catalog_after:
                return CatalogResult(tuple(reversed(seen)), complete=False)
            batch = newest_first[pos : pos + size]
            pos += size
            seen.extend(batch)
            if progress is not None and not progress(tuple(batch)):
                return CatalogResult(tuple(reversed(seen)), complete=False, stopped_early=True)
        return CatalogResult(tuple(reversed(seen)), complete=True)

    def resolve_url(self, url: str) -> str | None:
        m = _URL_RE.match(url.strip())
        return m.group(1) if m else None

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        with self._fetch("page_descriptor", unit_key, None, ticket):
            count = _page_count(unit_key)
            if count is None:
                raise SourceError("not_found", f"{unit_key} has no pages")
            return PageDescriptor(
                unit_key, "v1", "orig", tuple(f"p{i + 1}.png" for i in range(count)), clock.now_iso()
            )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        with self._fetch("fetch_page", unit_key, index, ticket):
            if not 0 <= index < desc.count:
                raise SourceError("not_found", "page index")
            return FetchedImage(_page_png(unit_key, index), "image/png")

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        self._enter("book_file", unit_key, None, ticket)
        if unit_key == "fp-1":
            return FileRef(f"https://{_HOST}/files/fp-1.pdf", "pdf", len(_pdf()))
        if unit_key in ("fb-1", "fk-1"):
            return FileRef(f"https://{_HOST}/files/{unit_key}.epub", "epub")
        raise SourceError("not_found", f"{unit_key} is not a book")

    def _book_bytes(self, ref: FileRef) -> bytes:
        name = ref.url.rsplit("/", 1)[-1]
        if name == "fp-1.pdf":
            return _pdf()
        if name == "fb-1.epub":
            return _epub("A Fake Book", "en", False, 3)
        if name == "fk-1.epub":
            return _epub("كتاب تجريبي", "ar", True, 2)
        raise SourceError("not_found", name)

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        unit_key = ref.url.rsplit("/", 1)[-1].split(".")[0]
        with self._fetch("fetch_book", unit_key, None, ticket):
            data = self._book_bytes(ref)
            if len(data) > max_bytes:
                raise SourceError("too_large", "book over the byte cap")
            total = len(data)
            half = total // 2
            dest.write_bytes(data[:half])
            cb = self.book_progress
            if cb is not None:
                cb(half, total)
            if self._hold:
                self.download_held.set()
                self._release.wait(30)
            dest.write_bytes(data)
            if cb is not None:
                cb(total, total)
            return total

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        with self._fetch("fetch_cover", url.rsplit("/", 1)[-1], None, ticket):
            return FetchedImage(_cover_png(url), "image/png")


class _Fetch:
    """Context manager: governor slot, then the fake latency spent while the slot is held."""

    def __init__(self, fake: FakeAdapter, method: str, unit_key: str, index: int | None, slot: Any) -> None:
        self._fake = fake
        self._key = (method, unit_key, index)
        self._slot = slot

    def __enter__(self) -> None:
        self._slot.__enter__()
        with self._fake._lock:
            self._fake.executed.append(self._key)
        self._fake.started[self._key].set()
        if self._fake.latency_s:
            self._fake._sleep(self._fake.latency_s)

    def __exit__(self, *exc: object) -> None:
        self._slot.__exit__(*exc)
