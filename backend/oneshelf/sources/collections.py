"""Search verified editions locally. Fetch the actual file, chapter or comic only on demand."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.settings import defaults
from oneshelf.settings.defaults import CollectionWork
from oneshelf.sources import collection_pages as pages
from oneshelf.sources import html as h
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HttpClientLike,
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
from oneshelf.sources.wikisource.epub import write_text_epub


class CollectionAdapter:
    def __init__(self, sid: str) -> None:
        spec = defaults.COLLECTIONS[sid]
        self.hosts = tuple(spec["hosts"])
        self.host_classes = h.build_host_classes(self.hosts, defaults.COLLECTION_CLASSES)
        self.works = {w["key"]: w for w in spec["works"]}
        self._by_url = {w["url"]: w for w in spec["works"]}
        self.mode = spec["mode"]
        self._stack: HttpStack | None = None
        self._http: HttpClientLike | None = None
        self.book_progress: Callable[[int, int | None], None] | None = None
        self.info = SourceInfo(
            id=sid,
            name=spec["name"],
            kinds=("manga",) if self.mode == "images" else ("book",),
            languages=tuple(sorted({w["lang"] for w in self.works.values()})),
            capabilities=frozenset(
                {"work", "catalog", "search", "pages" if self.mode == "images" else "book_file"}
            ),
            homepage_url="https://" + urlsplit(spec["works"][0]["url"]).netloc + "/",
            attribution=spec["name"],
            default_settings=defaults.SOURCE_DEFAULT_SETTINGS[sid],
            book_format=None if self.mode == "images" else "pdf" if self.mode == "pdf" else "epub",
        )

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self.bind_http(stack.http)

    def bind_http(self, http: HttpClientLike) -> None:
        self._http = http

    def configure(self, settings: Mapping[str, Any]) -> None:
        if settings:
            raise ValueError("No collection settings")

    def close(self) -> None:
        if self._stack:
            self._stack.close()
            self._stack = None
        self._http = None

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if not self._http:
            return ("unavailable", "No HTTP client bound")
        err = self._http.last_transport_error()
        return ("unavailable", err) if err in ("tls", "connect") else ("ok", None)

    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "No HTTP client bound")
        return self._http

    def _page(self, url: str, ticket: Ticket | None) -> h.HTMLParser:
        return h.parse(
            self._client().get_text(url, priority=ticket or Priority.INTERACTIVE, accept="text/html")
        )

    def _work(self, key: str) -> CollectionWork:
        if key not in self.works:
            raise SourceError("not_found", "Unknown work")
        return self.works[key]

    def resolve_url(self, url: str) -> str | None:
        work = self._by_url.get(url.strip())
        return work["key"] if work else None

    def get_work(self, source_key: str) -> WorkMeta:
        w = self._work(source_key)
        return WorkMeta(
            source_key=source_key,
            title=w["title"],
            creator=w.get("author"),
            content_type=self.info.kinds[0],
            original_language=w["lang"],
            languages=(w["lang"],),
            reading_direction="vertical"
            if self.info.id in ("mangapark", "starzmanga")
            else "rtl"
            if w["lang"] == "ar"
            else "ltr",
        )

    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        words = h.normalize_title(query).split()
        if page != 1 or not words:
            return SearchResult((), None)
        key = self.resolve_url(query)
        hits = []
        for w in self.works.values():
            if languages and w["lang"] not in languages:
                continue
            hay = h.normalize_title(" ".join([w["title"], w.get("author", ""), self.info.name]))
            if w["key"] == key or all(word in hay for word in words):
                hits.append(self.get_work(w["key"]))
        hits.sort(key=lambda hit: hit.title != query)
        return SearchResult(tuple(hits), None)

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        w = self._work(source_key)
        if self.info.id in pages.CONTENTS:
            units = pages.chapters(self.info.id, w, self._page(w["url"], ticket))
        elif "count" in w:
            units = tuple(
                UnitMeta(
                    source_key=f"{source_key}|{w['url'][:-5]}_{i}.html",
                    title=f"Chapter {i}",
                    number=str(i),
                    availability="available",
                )
                for i in range(1, w["count"] + 1)
            )
        else:
            units = (
                UnitMeta(
                    source_key=source_key, title=w["title"], availability="available", unit_type="one_shot"
                ),
            )
        if progress:
            progress(units)
        return CatalogResult(units, complete=True)

    def _unit_url(self, unit_key: str) -> str:
        key, sep, url = unit_key.partition("|")
        work = self._work(key)
        if not sep:
            url = work["url"]
        if not pages.is_chapter(self.info.id, work, url):
            raise SourceError("not_found", "Unknown chapter")
        return url

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        if self.info.book_format is None:
            raise SourceError("capability")
        return FileRef(self._unit_url(unit_key), self.info.book_format)

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        if ref.format != self.info.book_format:
            raise SourceError("capability")
        w = self._by_url.get(ref.url)
        if self.info.id in pages.CONTENTS or self.info.id in ("wuxiabox", "wuxiaspot"):
            w = next((v for v in self.works.values() if pages.is_chapter(self.info.id, v, ref.url)), None)
        if w is None:
            raise SourceError("forbidden_host", "Not a collection file")
        limit = min(max_bytes, defaults.BOOK_MAX_BYTES)
        if self.mode == "text":
            doc = self._page(ref.url, ticket)
            blocks = pages.paragraphs(self.info.id, doc)
            title = h.text(doc.css_first("title")) if ref.url != w["url"] else w["title"]
            size = write_text_epub(
                dest,
                [blocks],
                title=title or w["title"],
                author=w.get("author"),
                identifier=self.info.id + ":" + hashlib.sha256(ref.url.encode()).hexdigest(),
                source_url=ref.url,
                lang=w["lang"],
                direction="rtl" if w["lang"] == "ar" else "ltr",
                credit=self.info.name,
            )
            if size > limit:
                dest.unlink(missing_ok=True)
                raise SourceError("too_large")
            return size
        size = self._client().download(
            ref.url, dest, priority=ticket, max_bytes=limit, on_progress=self.book_progress
        )
        magic = b"%PDF-" if ref.format == "pdf" else b"PK\x03\x04"
        with dest.open("rb") as f:
            if f.read(len(magic)) == magic:
                return size
        dest.unlink(missing_ok=True)
        raise SourceError("unavailable", "Missing book file")

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        if self.mode != "images":
            raise SourceError("capability")
        url = self._unit_url(unit_key)
        items = pages.images(self.info.id, self.hosts, url, self._page(url, ticket))
        version = hashlib.sha256("\n".join(items).encode()).hexdigest()[:16]
        return PageDescriptor(
            unit_key, version, "orig", items, datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        )

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        if self.mode != "images" or desc.unit_key != unit_key or not 0 <= index < desc.count:
            raise SourceError("not_found")
        self._unit_url(unit_key)
        url = desc.items[index]
        if not pages.image_allowed(self.info.id, self.hosts, url):
            raise SourceError("forbidden_host")
        r = self._client().get_bytes(url, priority=ticket, max_bytes=defaults.PAGE_MAX_BYTES)
        return FetchedImage(r.data, r.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability")

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability")
