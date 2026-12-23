"""Let's Read (The Asia Foundation): illustrated children's books, a Creative Commons licence per book.

The public JSON API the site's own pages call, on ``www.letsreadasia.org`` only (the bare host redirects its
robots.txt), and the EPUB and cover files it names on ``storage.googleapis.com``. No key, cookie or token.
A work is one book in one language: its key is ``{Let's Read language id}/{master book id}``. There is no
Arabic. Endpoints and robots verdicts: ``docs/source-ledger/letsread.md``.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from itertools import zip_longest
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, quote, unquote, urlsplit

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

ORIGIN = "https://www.letsreadasia.org"
_API = f"{ORIGIN}/api"
_FILES_HOST = "storage.googleapis.com"
_BUCKETS = ("/lets-read-asia/", "/lets-read-dev.appspot.com/")
_RECHECK_S = 600.0
_MAX_SEARCH_PAGE = 200
_EPUB_MAGIC = b"PK\x03\x04"
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_KEY = re.compile(rf"(\d{{1,20}})/({_UUID})")
_BOOK_PATH = re.compile(rf"/book/({_UUID})/?")

# (our code, the API's ISO code, the API's language id), from /api/language/by_type on 2026-12-23: every
# language with a usable ISO code and at least one book. One id per code: the largest where a language has
# several scripts or countries. Dari is filed under Persian. Sign languages (video) are left out.
_LANGUAGE_TABLE: tuple[tuple[str, str, str], ...] = (
    ("en", "eng", "4846240843956224"),
    ("ur", "urd", "5732871486570496"),
    ("bn", "ben", "5160053283749888"),
    ("ne", "npi", "6198363926036480"),
    ("my", "mya", "6220883353927680"),
    ("fil", "fil", "4901808300359680"),
    ("id", "ind", "6260074016145408"),
    ("lo", "lao", "5693766841139200"),
    ("km", "khm", "5190826808311808"),
    ("th", "tha", "5018465005993984"),
    ("msb", "msb", "6030433890336768"),
    ("tet", "tet", "5753776761733120"),
    ("mn", "mon", "5949156318248960"),
    ("dv", "div", "5250369328250880"),
    ("bto", "bto", "5695244747145216"),
    ("krj", "krj", "6205528637177856"),
    ("new", "new", "5634448661938176"),
    ("bcl", "bcl", "5991442983944192"),
    ("vi", "vie", "5760760286281728"),
    ("hil", "hil", "4865543077101568"),
    ("jv", "jav", "6037228471975936"),
    ("fa", "prs", "5691900216475648"),
    ("ps", "pus", "5647514099253248"),
    ("taj", "taj", "5670333812047872"),
    ("tl", "tgl", "5727400390295552"),
    ("kac", "kac", "6223204989272064"),
    ("ceb", "ceb", "5603275231461376"),
    ("lif", "lif", "5698817011744768"),
    ("ksw", "ksw", "5956144590749696"),
    ("min", "min", "5087960378638336"),
    ("thl", "thl", "4652254699192320"),
    ("fj", "fij", "6646537565241344"),
    ("ban", "ban", "5757156540284928"),
    ("su", "sun", "5638939092189184"),
    ("tpi", "tpi", "5289031329906688"),
    ("gal", "gal", "5952981967568896"),
    ("bkx", "bkx", "6264899672473600"),
    ("ddg", "ddg", "5134873845563392"),
    ("bbc", "bbc", "5663693268320256"),
    ("mdh", "mdh", "5716685352861696"),
    ("mrw", "mrw", "6312996056858624"),
    ("hmo", "hmo", "5638958488748032"),
    ("rbl", "rbl", "5380409184485376"),
    ("srv", "srv", "5988994399600640"),
    ("enq", "enq", "5070006586966016"),
    ("hif", "hif", "6532230147997696"),
    ("akl", "akl", "6628418258993152"),
    ("rtm", "rtm", "6561808000221184"),
    ("sm", "sm", "5658552050909184"),
    ("to", "ton", "6323411903578112"),
    ("ms", "msa", "5996495956344832"),
    ("rki", "rki", "5646949394939904"),
    ("cnh", "cnh", "4923504499621888"),
    ("meu", "meu", "5350065867063296"),
    ("med", "med", "6258917185683456"),
    ("bzi", "bzi", "5087288098816000"),
    ("si", "sin", "5740942724169728"),
)
_ID_OF = {code: lid for code, _, lid in _LANGUAGE_TABLE}
_CODE_OF_ID = {lid: code for code, _, lid in _LANGUAGE_TABLE}
_CODE_OF_ISO = {iso: code for code, iso, _ in _LANGUAGE_TABLE}
_SEARCH_MAX_LANGUAGES = 3  # one request per language: the first ones of the profile that the source has
_CREDITS = (
    ("AUTHOR", "Author"),
    ("ILLUSTRATOR", "Illustrator"),
    ("PUBLISHER", "Publisher"),
    ("EDITOR", "Editor"),
)


def _file_url(url: Any, *, suffix: str = "") -> str | None:
    """A file of the project's own buckets on ``storage.googleapis.com``, as ``https``; else None."""
    if not isinstance(url, str):
        return None
    if url.startswith(f"http://{_FILES_HOST}/"):
        url = "https://" + url.removeprefix("http://")
    clean = h.clean_url(url, f"https://{_FILES_HOST}/", (_FILES_HOST,))
    if clean is None:
        return None
    parts = urlsplit(clean)
    path = unquote(parts.path)
    if parts.netloc != _FILES_HOST or parts.query or not path.startswith(_BUCKETS):
        return None
    if ".." in path.split("/") or "\\" in path or not path.endswith(suffix):
        return None
    return clean


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _names(book: Mapping[str, Any], role: str) -> str:
    roles = book.get("collaboratorsByRole")
    people = roles.get(role) if isinstance(roles, dict) else None
    return ", ".join(n for p in people or () if isinstance(p, dict) if (n := _text(p.get("name"))))


def _language(book: Mapping[str, Any]) -> str:
    """Our code for a book's language: by the language id, else by its ISO code."""
    lang = book.get("language")
    iso = _text(lang.get("languageISOCode")) if isinstance(lang, dict) else ""
    return _CODE_OF_ID.get(str(book.get("languageId"))) or _CODE_OF_ISO.get(iso) or "und"


def _key_of(book: Mapping[str, Any]) -> str | None:
    key = f"{book.get('languageId')}/{book.get('masterBookId')}"
    return key if _KEY.fullmatch(key) else None


def _page_url(key: str) -> str:
    lid, book = key.split("/")
    return f"{ORIGIN}/book/{book}?bookLang={lid}"


def _listing(book: Mapping[str, Any], key: str) -> Listing:
    credits = [f"{label}: {who}" for role, label in _CREDITS if (who := _names(book, role))]
    licence = _text(book.get("license"))
    about = [_text(book.get("description")), *credits, f"Licence: {licence}" if licence else ""]
    return Listing(
        source_key=key,
        title=_text(book.get("name")),
        description="\n".join(x for x in about if x) or None,
        creator=_names(book, "AUTHOR") or _names(book, "ILLUSTRATOR") or None,
        content_type="book",
        languages=(_language(book),),
        cover_url=_file_url(book.get("coverImageUrl")),
        source_url=_page_url(key),
    )


def _check_key(key: str) -> tuple[str, str]:
    m = _KEY.fullmatch(key) if isinstance(key, str) else None
    if m is None:
        raise SourceError("not_found", "not a Let's Read book key")
    return m.group(1), m.group(2)


class LetsReadAdapter:
    def __init__(
        self, http: HttpClientLike | None = None, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.LETSREAD_HOSTS, defaults.LETSREAD_CLASSES
        )
        self.info = SourceInfo(
            id="letsread",
            name="Let's Read",
            kinds=("book",),
            languages=tuple(_ID_OF),
            capabilities=frozenset({"search", "work", "catalog", "book_file"}),
            homepage_url=f"{ORIGIN}/",
            attribution="Let's Read, The Asia Foundation — Creative Commons licence per book",
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS["letsread"],
            rating_scheme=None,
            book_format="epub",
        )
        self._http = http
        self._stack: HttpStack | None = None
        self._clock = clock
        self._down: tuple[str, float] | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("Let's Read has no settings")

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
            raise SourceError("unavailable", "Let's Read has no HTTP client bound")
        if self._down is not None and self._clock() - self._down[1] < _RECHECK_S:
            raise SourceError("unavailable", f"Let's Read unreachable ({self._down[0]})")
        try:
            result = fn(http)
        except SourceError:
            err = http.last_transport_error()
            if err in ("tls", "connect"):
                self._down = (err, self._clock())
            raise
        self._down = None
        return result

    def _json(self, url: str, ticket: Ticket | Priority) -> dict[str, Any]:
        data = self._call(lambda c: c.get_json(url, priority=ticket))
        if not isinstance(data, dict):
            raise SourceError("parse_error", "Let's Read answered something else than an object")
        return data

    def _book(self, key: str, ticket: Ticket | Priority) -> dict[str, Any]:
        lid, book = _check_key(key)
        url = f"{_API}/v5/book/preview/language/{lid}/book/{book}?signLanguage=false"
        data = self._json(url, ticket)
        if not _text(data.get("name")):
            raise SourceError("parse_error", "Let's Read book without a title")
        return data

    # ---- search ----------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        q = query.strip()
        wanted = dict.fromkeys(x.lower().split("-")[0] for x in languages) or {"en": None}
        codes = [c for c in wanted if c in _ID_OF][:_SEARCH_MAX_LANGUAGES]
        if not q or not codes or not 1 <= page <= _MAX_SEARCH_PAGE:
            return SearchResult((), None)
        cursor = "" if page == 1 else str(page - 1)  # the API's cursor is the number of pages already read
        found: list[list[Listing]] = []
        more = False
        for code in codes:
            url = (
                f"{_API}/book/elastic/search/?searchText={quote(q, safe='')}&lId={_ID_OF[code]}"
                f"&limit={defaults.LETSREAD_SEARCH_PAGE_SIZE}&cursor={cursor}"
            )
            data = self._json(url, Priority.INTERACTIVE)
            books = data.get("other")
            if not isinstance(books, list):
                raise SourceError("parse_error", "Let's Read search without a book list")
            hits = [
                _listing(b, key)
                for b in books
                if isinstance(b, dict) and (key := _key_of(b)) and _text(b.get("name"))
            ]
            found.append(hits)
            more = more or bool(hits and data.get("cursorWebSafeString"))
        items = tuple(x for row in zip_longest(*found) for x in row if x is not None)
        return SearchResult(items, page + 1 if more and page < _MAX_SEARCH_PAGE else None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
        except ValueError:
            return None
        if parts.scheme != "https" or parts.netloc.lower() not in (
            "www.letsreadasia.org",
            "letsreadasia.org",
        ):
            return None
        m = _BOOK_PATH.fullmatch(parts.path)
        lid = parse_qs(parts.query).get("bookLang", [_ID_OF["en"]])[0]
        key = f"{lid}/{m.group(1)}" if m else ""
        return key if _KEY.fullmatch(key) else None

    # ---- work / catalogue / file -----------------------------------------------------------
    def get_work(self, source_key: str) -> WorkMeta:
        book = self._book(source_key, Priority.INTERACTIVE)
        base = _listing(book, source_key)
        lang = book.get("language")
        rtl = isinstance(lang, dict) and lang.get("direction") == "RTL"
        fields = {f: getattr(base, f) for f in base.__dataclass_fields__}
        return WorkMeta(**fields, reading_direction="rtl" if rtl else "ltr")

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        book = self._book(source_key, ticket or Priority.INTERACTIVE)
        link = _file_url(book.get("epubUrl"), suffix=".epub")
        unit = UnitMeta(
            source_key=source_key,
            title=_text(book.get("name")),
            unit_type="one_shot",
            availability="available" if link else "external",
            external_url=None if link else _page_url(source_key),
        )
        if progress is not None:
            progress((unit,))
        return CatalogResult((unit,), complete=True)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        book = self._book(unit_key, ticket or Priority.INTERACTIVE)
        link = _file_url(book.get("epubUrl"), suffix=".epub")
        if link is None:
            raise SourceError("capability", "this book has no EPUB")
        return FileRef(url=link, format="epub")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != "epub":
            raise SourceError("capability", "Let's Read books are fetched as EPUB")
        url = _file_url(ref.url, suffix=".epub")
        if url is None:
            raise SourceError("forbidden_host", "file is not a Let's Read EPUB")
        cap = min(max_bytes, defaults.BOOK_MAX_BYTES)
        try:
            size = self._call(
                lambda c: c.download(
                    url, dest, priority=ticket, max_bytes=cap, on_progress=self.book_progress
                )
            )
            with dest.open("rb") as f:
                if f.read(len(_EPUB_MAGIC)) != _EPUB_MAGIC:
                    raise SourceError("unavailable", "the download was not an EPUB")
        except SourceError as e:
            if e.code != "preempted":  # a preempted download keeps its partial file and resumes
                dest.unlink(missing_ok=True)
            raise
        return int(size)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = _file_url(url)
        if clean is None:
            raise SourceError("forbidden_host", "cover is not one of Let's Read's files")
        res = self._call(lambda c: c.get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES))
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "Let's Read books are read as EPUB, not as page images")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "Let's Read books are read as EPUB, not as page images")
