"""Give My Regards to Black Jack (ブラックジャックによろしく) by Shuho Sato, free for any use with credit.

The publisher (Sato Manga Works, densho810.com) offers the 13 volumes in Japanese and English, each as a zip that
holds one image PDF. One work per language edition, one unit per volume, read through the PDF renderer
(``page_source = "pdf"``), right to left in both editions (the English one is not mirrored). The volume list is the
links of ``/free/``; search and work are the two editions and need no request. The licence fixes the title and
author strings, so they are never edited (docs/source-ledger/blackjack.md).
"""

from __future__ import annotations

import os
import re
import zipfile
import zlib
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Literal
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
    Priority,
    SearchResult,
    SourceError,
    SourceInfo,
    Ticket,
    UnitMeta,
    WorkMeta,
)
from oneshelf.sources.http import HttpStack

ORIGIN = "https://densho810.com"
_LIST_URL = f"{ORIGIN}/free/"
_COVER_URL = f"{ORIGIN}/free/img/img-free-0.png"  # volume 1
_TITLES = {"ja": "ブラックジャックによろしく", "en": "Give My Regards to Black Jack"}
_CREATORS = {"ja": "佐藤秀峰", "en": "SHUHO SATO"}
_VOLUMES = 13
_ZIP_NAME = re.compile(r"^(?:(?P<ja>[0-9]{3})bj|enbj(?P<en>[0-9]{3}))\.zip$")
_ZIP_PATH = re.compile(r"^/free/dl/(?:[0-9]{3}bj|enbj[0-9]{3})\.zip$")
_COVER_PATH = re.compile(r"^/free/img/img-free-[0-9]{1,2}\.png$")
_CHUNK = 1 << 20


def _lang(key: str) -> str:
    if key not in _TITLES:
        raise SourceError("not_found", "unknown edition")
    return key


def _split_unit(unit_key: str) -> tuple[str, int]:
    lang, _, number = unit_key.partition("/")
    if lang in _TITLES and number in {str(n) for n in range(1, _VOLUMES + 1)}:
        return lang, int(number)
    raise SourceError("not_found", "unknown volume")


def _zip_volume(name: str) -> tuple[str, int] | None:
    m = _ZIP_NAME.match(name)
    if m is None:
        return None
    lang = "ja" if m.group("ja") else "en"
    n = int(m.group(lang))
    return (lang, n) if 1 <= n <= _VOLUMES else None


def _unpack(archive: Path, member: str, max_bytes: int) -> int:
    """Replace ``archive`` with its one PDF. The other entries (macOS metadata) are never read."""
    part = archive.with_name(archive.name + ".pdf")
    try:
        with zipfile.ZipFile(archive) as z, z.open(member) as src, part.open("wb") as out:
            size = 0
            while chunk := src.read(_CHUNK):
                if size == 0 and not chunk.startswith(b"%PDF-"):
                    raise SourceError("unavailable", "the volume archive does not hold a PDF")
                size += len(chunk)
                if size > max_bytes:
                    raise SourceError("too_large", "the volume PDF is over the size cap")
                out.write(chunk)
        if not size:
            raise SourceError("unavailable", "the volume PDF is empty")
        os.replace(part, archive)
        return size
    except (zipfile.BadZipFile, zlib.error, KeyError, EOFError, RuntimeError, NotImplementedError) as e:
        raise SourceError("unavailable", "the volume archive is damaged") from e
    finally:
        part.unlink(missing_ok=True)


class BlackJackAdapter:
    info = SourceInfo(
        id="blackjack",
        name="Black Jack ni Yoroshiku",
        kinds=("manga",),
        languages=("ja", "en"),
        capabilities=frozenset({"search", "work", "catalog", "book_file"}),
        homepage_url=_LIST_URL,
        attribution=(
            "ブラックジャックによろしく 佐藤秀峰 · Give My Regards to Black Jack SHUHO SATO (densho810.com)"
        ),
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["blackjack"],
        rating_scheme="mangadex",  # a medical drama with adult themes: "suggestive"
        book_format="pdf",
    )

    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = h.build_host_classes(
            defaults.BLACKJACK_HOSTS, defaults.BLACKJACK_CLASSES
        )
        self._http = http
        self._stack: HttpStack | None = None

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, object]) -> None:
        if settings:
            raise ValueError("this source has no settings")

    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

    def close(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- editions and volumes --------------------------------------------------------------
    @staticmethod
    def _work(lang: str) -> WorkMeta:
        return WorkMeta(
            source_key=lang,
            title=_TITLES[lang],
            alt_titles=tuple(t for k, t in _TITLES.items() if k != lang),
            creator=_CREATORS[lang],
            content_type="manga",
            original_language="ja",
            languages=(lang,),
            cover_url=_COVER_URL,
            source_url=_LIST_URL,
            content_rating="suggestive",
            reading_direction="rtl",
        )

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        if page > 1:
            return SearchResult((), None)
        words = h.normalize_title(query).split()
        hay = h.normalize_title(" ".join([*_TITLES.values(), *_CREATORS.values()]))
        if not all(w in hay for w in words):
            return SearchResult((), None)
        items: list[Listing] = [self._work(lang) for lang in _TITLES if lang in languages]
        return SearchResult(tuple(items), None)

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "a finished series has no latest list")

    def get_work(self, source_key: str) -> WorkMeta:
        return self._work(_lang(source_key))

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        lang = _lang(source_key)
        doc = h.parse(
            self._client().get_text(_LIST_URL, priority=ticket or Priority.INTERACTIVE, accept="text/html")
        )
        numbers: set[int] = set()
        for link in doc.css("a"):
            found = _zip_volume((link.attributes.get("href") or "").removeprefix("dl/"))
            if found is not None and found[0] == lang:
                numbers.add(found[1])
        if not numbers:
            raise SourceError("parse_error", "the download page links no volumes")
        units = tuple(
            UnitMeta(
                source_key=f"{lang}/{n}",
                title=f"第{n}巻" if lang == "ja" else f"Volume {n}",
                number=str(n),
                volume=str(n),
                unit_type="other",
                availability="available",
            )
            for n in sorted(numbers)
        )
        return CatalogResult(units, complete=True)

    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in defaults.BLACKJACK_HOSTS:
            return None
        if port is not None:
            return None
        if parts.path in ("/free", "/free/"):
            return "ja"
        if not _ZIP_PATH.match(parts.path):
            return None
        found = _zip_volume(parts.path.rsplit("/", 1)[1])
        return found[0] if found else None

    # ---- the volume file -------------------------------------------------------------------
    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        lang, n = _split_unit(unit_key)
        name = f"{n:03d}bj" if lang == "ja" else f"enbj{n:03d}"
        return FileRef(f"{ORIGIN}/free/dl/{name}.zip", "pdf", defaults.BLACKJACK_PDF_BYTES[lang][n - 1])

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        url = h.clean_url(ref.url, ORIGIN + "/", defaults.BLACKJACK_HOSTS)
        path = urlsplit(url).path if url else ""
        if url is None or not _ZIP_PATH.match(path):
            raise SourceError("forbidden_host", "not a volume download link")
        # The zip lands in ``dest`` itself, so a paused download keeps its partial file and resumes (Range); it is
        # smaller than the PDF, so the same cap holds. http.download removes what cannot be resumed.
        self._client().download(url, dest, priority=ticket, max_bytes=max_bytes)
        try:
            return _unpack(dest, path.rsplit("/", 1)[1].removesuffix(".zip") + ".pdf", max_bytes)
        except (SourceError, OSError):
            dest.unlink(missing_ok=True)  # a complete but unusable download: fetch it again next time
            raise

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.BLACKJACK_HOSTS)
        if clean is None or not _COVER_PATH.match(urlsplit(clean).path):
            raise SourceError("forbidden_host", "cover is not a volume image of this series")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(res.data, res.media_type)

    # ---- not supported ---------------------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "volumes are PDF files")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "volumes are PDF files")
