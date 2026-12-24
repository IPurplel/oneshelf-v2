"""Tapas (comics) at an owner-set access level (O-12; link / catalog / read). docs/source-ledger/tapas.md.

Search is robots-disallowed and never offered; ``/mature`` is robots-disallowed and never requested. Episodes the
site marks wait-or-pay / wait-until-free / charging are ``external`` at every level and never fetched; nothing
here touches coins, Ink or a login. All traffic goes through the injected stack (robots, egress, governor);
no browser, no session state, no custom request identity.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from oneshelf.core import clock
from oneshelf.settings import defaults
from oneshelf.sources import html as h
from oneshelf.sources.access import (
    AccessLevel,
    advertised_levels,
    capabilities_for,
    effective_level,
    parse_access,
    unit_availability,
)
from oneshelf.sources.base import (
    CatalogResult,
    FetchedImage,
    FileRef,
    HostClass,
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

ORIGIN = "https://tapas.io"
_HOST = "tapas.io"
_DEFAULT: AccessLevel = "link"
_READ_BUILT = False  # O-12: built but disabled until the owner chooses ``read`` (ARCHITECTURE 7.4)
_HTML = "text/html"
_JSON = "application/json"
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~-]*$")
_EPISODE_ID = re.compile(r"^[0-9]{1,12}$")
_NUMBER = re.compile(r"([0-9]+(?:[.][0-9]+)?)")
_EXP = re.compile(r"exp=(\d+)")
_LOCK_FLAGS = ("data-is-wait-or-pay", "data-is-wuf", "data-is-wuf-plus", "data-is-charging")
_MAX_REMEMBERED = (
    512  # per-adapter memory is bounded like WEBTOON (phase-2 LATER 3); the oldest entry is dropped
)


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.TAPAS_HOSTS, defaults.TAPAS_CLASSES)


def _info(level: AccessLevel) -> SourceInfo:
    return SourceInfo(
        id="tapas",
        name="Tapas",
        kinds=("comic",),
        languages=("en",),
        capabilities=capabilities_for(level, has_search=False),
        homepage_url=f"{ORIGIN}/",
        attribution="Tapas",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["tapas"],
        rating_scheme=None,
        progressive_catalog=level != "link",
        access_levels=advertised_levels(_READ_BUILT),
    )


def _series_url(key: str) -> str:
    return f"{ORIGIN}/series/{key}"


def _episode_url(episode_id: str) -> str:
    return f"{ORIGIN}/episode/{episode_id}"


def _check_key(key: str) -> str:
    if not _KEY.match(key):
        raise SourceError("not_found", "invalid Tapas series key")
    return key


def _check_episode(unit_key: str) -> str:
    if not _EPISODE_ID.match(unit_key):
        raise SourceError("not_found", "invalid Tapas episode key")
    return unit_key


class TapasAdapter:
    """Tapas (webtoon-style comics) at link / catalog / read access levels."""

    def __init__(self) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self.info = _info(_DEFAULT)
        self._http: HttpClientLike | None = None
        self._stack: HttpStack | None = None
        self._lock = threading.Lock()
        self._locked: dict[
            str, None
        ] = {}  # episode ids the list marked locked (never fetched); oldest dropped
        self._signed: dict[
            str, dict[str, str]
        ] = {}  # episode id -> {stable path: signed URL}; oldest dropped

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, Any]) -> None:
        extra = sorted(set(settings) - {"access"})
        if extra:
            raise ValueError(f"unknown settings: {extra}")
        self.info = _info(effective_level(parse_access(settings, _DEFAULT), _READ_BUILT))

    @property
    def _level(self) -> AccessLevel:
        return (
            "read"
            if "pages" in self.info.capabilities
            else ("catalog" if self.info.progressive_catalog else "link")
        )

    def bind_stack(self, stack: HttpStack) -> None:
        self._stack = stack
        self._http = stack.http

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

    def _client(self) -> HttpClientLike:
        if self._http is None:
            raise SourceError("unavailable", "Tapas has no HTTP client bound")
        return self._http

    def _now_epoch(self) -> float:
        return time.time()

    # ---- unsupported -----------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        raise SourceError("capability", "Tapas search is disallowed by robots.txt")

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "Tapas has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "Tapas has no book files")

    # ---- url / work ------------------------------------------------------------------------
    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() != _HOST or port is not None:
            return None
        segs = [s for s in parts.path.split("/") if s]
        if len(segs) < 2 or segs[0] != "series" or (len(segs) > 2 and segs[2] not in ("info", "episodes")):
            return None
        return segs[1] if _KEY.match(segs[1]) and segs[1] not in (".", "..") else None

    def get_work(self, source_key: str) -> WorkMeta:
        key = _check_key(source_key)
        doc = h.parse(
            self._client().get_text(f"{_series_url(key)}/info", priority=Priority.INTERACTIVE, accept=_HTML)
        )
        img = doc.css_first(".section__top .thumb img")
        title = ((img.attributes.get("alt") if img else None) or "").strip()
        if not title:
            raise SourceError("parse_error", "Tapas series page has no title")
        return WorkMeta(
            source_key=key,
            title=title,
            description=h.text(doc.css_first(".description__body")) or None,
            content_type="comic",
            languages=("en",),
            cover_url=h.attr_url(img, "src", ORIGIN + "/", defaults.TAPAS_HOSTS),
            source_url=_series_url(key),
            reading_direction="vertical",
        )

    # ---- catalogue -------------------------------------------------------------------------
    def _parse_episodes(self, body: str, level: AccessLevel) -> list[UnitMeta]:
        units: list[UnitMeta] = []
        for li in h.parse(body).css("li.body__item"):
            eid = (li.attributes.get("data-id") or "").strip()
            if not _EPISODE_ID.match(eid):
                continue
            locked = any((li.attributes.get(flag) or "").strip().lower() == "true" for flag in _LOCK_FLAGS)
            if locked:
                self._remember_locked(eid)
            link = h.clean_url(li.attributes.get("data-permalink") or "", ORIGIN + "/", (_HOST,))
            label = h.text(li.css_first("a.info__label"))
            num = _NUMBER.search(label)
            units.append(
                UnitMeta(
                    source_key=eid,
                    title=h.text(li.css_first("a.info__title")) or None,
                    number=num.group(1) if num else None,
                    availability=unit_availability(level, locked=locked),
                    external_url=link or _episode_url(eid),
                )
            )
        return units

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        key = _check_key(source_key)
        level = self._level
        series = _series_url(key)
        link_only = CatalogResult(
            (
                UnitMeta(
                    source_key="series", unit_type="one_shot", availability="external", external_url=series
                ),
            ),
            complete=True,
        )
        if level == "link":
            return link_only
        http = self._client()
        head = ticket or Ticket(Priority.INTERACTIVE)
        background = Ticket(Priority.BACKGROUND)
        headers = {"X-Requested-With": "XMLHttpRequest", "Referer": series}
        seen: set[str] = set()
        out: list[UnitMeta] = []
        complete = stopped = False
        for n in range(1, defaults.TAPAS_MAX_LIST_PAGES + 1):
            url = f"{series}/episodes?page={n}&sort=OLDEST&max_limit={defaults.TAPAS_EPISODES_PAGE}"
            try:
                raw = http.get_text(
                    url,
                    priority=head if n <= defaults.CATALOG_INTERACTIVE_PAGES else background,
                    accept=_JSON,
                    headers=headers,
                )
                batch = self._batch(raw, level, seen)
            except SourceError as e:
                if n == 1 and e.code == "robots_disallowed":
                    return link_only  # ARCHITECTURE 7.3: the capability is absent, the work still opens on the source
                if n == 1:
                    raise
                break  # a later page failed: keep what we have, incomplete
            if not batch:
                complete = True
                break
            seen.update(u.source_key for u in batch)
            out.extend(batch)
            if progress is not None and not progress(tuple(batch)):
                stopped = True
                break
        return CatalogResult(tuple(out), complete=complete, stopped_early=stopped)

    def _batch(self, raw: str, level: AccessLevel, seen: set[str]) -> list[UnitMeta]:
        try:
            body = json.loads(raw)["data"]["body"]
        except (ValueError, KeyError, TypeError) as e:
            raise SourceError("parse_error", "unexpected Tapas episode list") from e
        if not isinstance(body, str):
            raise SourceError("parse_error", "unexpected Tapas episode list")
        return [u for u in self._parse_episodes(body, level) if u.source_key not in seen]

    # ---- pages (access = read only; locked episodes are never fetched) -------------------------
    def _read_episode(self, eid: str, ticket: Ticket | Priority) -> list[tuple[str, str]]:
        """(stable path, signed URL) per image, in page order; off-host images keep their raw text."""
        url = _episode_url(eid)
        doc = h.parse(self._client().get_text(url, priority=ticket, accept=_HTML))
        out: list[tuple[str, str]] = []
        for img in doc.css("img.content__img"):
            raw = (img.attributes.get("data-src") or "").strip()
            if not raw:
                continue
            clean = h.clean_url(raw, url, (defaults.TAPAS_CLASSES["images"]["hosts"]))  # type: ignore[arg-type]
            out.append((urlsplit(clean).path, clean) if clean else (raw, ""))
        if not out:
            raise SourceError("unavailable", "Tapas episode lists no images (locked or removed)")
        return out

    def _remember_locked(self, eid: str) -> None:
        with self._lock:
            self._locked.pop(eid, None)
            if len(self._locked) >= _MAX_REMEMBERED:
                self._locked.pop(next(iter(self._locked)))
            self._locked[eid] = None

    def _remember_signed(self, eid: str, signed: dict[str, str]) -> None:
        with self._lock:
            self._signed.pop(eid, None)
            if len(self._signed) >= _MAX_REMEMBERED:
                self._signed.pop(next(iter(self._signed)))
            self._signed[eid] = signed

    def _guard_read(self, unit_key: str) -> str:
        if "pages" not in self.info.capabilities:
            raise SourceError("capability", "Tapas pages are not enabled at this access level")
        eid = _check_episode(unit_key)
        with self._lock:
            if eid in self._locked:
                raise SourceError("capability", "locked Tapas episodes open on the source")
        return eid

    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        eid = self._guard_read(unit_key)
        pairs = self._read_episode(eid, ticket)
        self._remember_signed(eid, {p: u for p, u in pairs if u})
        items = tuple(p for p, _ in pairs)
        return PageDescriptor(
            unit_key=eid,
            version=hashlib.sha256("\n".join(items).encode()).hexdigest()[:12],
            quality="orig",
            items=items,
            fetched_at=clock.now_iso(),
        )

    def _fresh(self, signed: str | None) -> bool:
        if not signed:
            return False
        m = _EXP.search(signed)
        return m is not None and int(m.group(1)) > self._now_epoch() + defaults.TAPAS_TOKEN_MARGIN_S

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        eid = self._guard_read(unit_key)
        if not 0 <= index < len(desc.items):
            raise SourceError("not_found", f"page {index} out of range")
        item = desc.items[index]
        if not item.startswith("/"):
            raise SourceError("forbidden_host", "image is not on a Tapas image host")
        with self._lock:
            signed = self._signed.get(eid, {}).get(item)
        if not self._fresh(signed):  # signed URLs expire and are never persisted: read the episode page again
            pairs = self._read_episode(eid, ticket)
            fresh = {p: u for p, u in pairs if u}
            self._remember_signed(eid, fresh)
            signed = fresh.get(item)
        if not signed:
            raise SourceError("not_found", "page is no longer listed by the episode")
        res = self._client().get_bytes(
            signed,
            priority=ticket,
            max_bytes=defaults.PAGE_MAX_BYTES,
            headers={"Referer": _episode_url(eid)},
        )
        return FetchedImage(res.data, res.media_type)

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.TAPAS_HOSTS)
        if clean is None:
            raise SourceError("forbidden_host", "cover is not on a Tapas host")
        res = self._client().get_bytes(clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES)
        return FetchedImage(res.data, res.media_type)
