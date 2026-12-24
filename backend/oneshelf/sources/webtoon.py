"""WEBTOON (comics) at an owner-set access level (O-11; link / catalog / read).

``link``: a pasted series URL gives title/cover and one external unit. ``catalog``: the episode list from the
site's episode API, every episode ``external``. ``read`` (pages inside OneShelf) is NOT built: the terms of use
forbid fetching and caching episode images, and the owner chose link-out (O-11). Until the owner picks ``read``
and the plan's [read] tasks are done, ``read`` behaves like ``catalog`` and ``page_descriptor`` raises
``capability``. Search is robots-disallowed and never offered. Locked (paid) episodes are always ``external``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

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

ORIGIN = "https://www.webtoons.com"
_DEFAULT: AccessLevel = "link"
_READ_BUILT = False  # flips with the [read] package, after the owner chooses ``read`` (plan O-11)
_HTML = "text/html"
_KEY = re.compile(r"^([a-z]{2}(?:-[a-z]+)?):([0-9]{1,12})$")
_PATH = re.compile(r"^/([a-z]{2}(?:-[a-z]+)?)/([^/?#]+)/([^/?#]+)/(?:list|[^/?#]+/viewer)$")
_NUM = re.compile(r"Ep\.?\s*([0-9]+(?:\.[0-9]+)?)")
_SEASON = re.compile(r"Season\s*([0-9]+)")
_HOSTS = ("www.webtoons.com", "m.webtoons.com")
_IMAGE_HOSTS = tuple(x for x in defaults.WEBTOON_HOSTS if x.endswith("pstatic.net"))
_MAX_REMEMBERED = 512
_AGE_MARKERS = ("age_gate", "agegate", "age-gate", "/member/login")


def host_classes_from_defaults() -> tuple[HostClass, ...]:
    return h.build_host_classes(defaults.WEBTOON_HOSTS, defaults.WEBTOON_CLASSES)


def _info(level: AccessLevel) -> SourceInfo:
    return SourceInfo(
        id="webtoon",
        name="WEBTOON",
        kinds=("comic",),
        languages=defaults.WEBTOON_LANGS,
        capabilities=capabilities_for(level, has_search=False),
        homepage_url=f"{ORIGIN}/",
        attribution="WEBTOON",
        default_settings=defaults.SOURCE_DEFAULT_SETTINGS["webtoon"],
        rating_scheme=None,
        progressive_catalog=level != "link",
        access_levels=advertised_levels(_READ_BUILT),
    )


def _parse_key(key: str) -> tuple[str, str]:
    m = _KEY.match(key)
    if not m or m.group(1) not in defaults.WEBTOON_LANGS:
        raise SourceError("not_found", "invalid WEBTOON work key")
    return m.group(1), m.group(2)


def _locked(ep: Mapping[str, Any]) -> bool:
    """Provisional (V-1 not yet run on the home server): any flag that suggests a paid/locked episode."""
    if ep.get("isFree") is False:
        return True
    return any(ep.get(k) is True for k in ("isLocked", "locked", "fastPass", "dailyPass", "paid"))


def _iso(millis: Any) -> str | None:
    if not isinstance(millis, (int, float)) or isinstance(millis, bool):
        return None
    try:
        return datetime.fromtimestamp(millis / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    except (OverflowError, OSError, ValueError):
        return None


class WebtoonAdapter:
    def __init__(self, http: HttpClientLike | None = None) -> None:
        self.host_classes: tuple[HostClass, ...] = host_classes_from_defaults()
        self.info = _info(_DEFAULT)
        self._level: AccessLevel = _DEFAULT
        self._http = http
        self._stack: HttpStack | None = None
        self._paths: dict[str, str] = {}  # work key -> series path as pasted by the user

    # ---- plumbing --------------------------------------------------------------------------
    def configure(self, settings: Mapping[str, Any]) -> None:
        extra = sorted(set(settings) - {"access"})
        if extra:
            raise ValueError(f"unknown settings: {extra}")
        self._level = effective_level(parse_access(settings, _DEFAULT), _READ_BUILT)
        self.info = _info(self._level)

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
            raise SourceError("unavailable", "WEBTOON has no HTTP client bound")
        return self._http

    def status(self) -> tuple[Literal["ok", "unavailable"], str | None]:
        if self._http is None:
            return ("unavailable", "no HTTP client bound")
        err = self._http.last_transport_error()
        if err in ("tls", "connect", "refused"):
            return ("unavailable", err)
        return ("ok", None)

    # ---- urls ------------------------------------------------------------------------------
    def resolve_url(self, url: str) -> str | None:
        try:
            parts = urlsplit(url.strip())
            port = parts.port
        except ValueError:
            return None
        if parts.scheme != "https" or (parts.hostname or "").lower() not in _HOSTS or port is not None:
            return None
        m = _PATH.match(parts.path)
        if not m or m.group(1) not in defaults.WEBTOON_LANGS:
            return None
        n = (parse_qs(parts.query).get("title_no") or [""])[0]
        if not n.isdigit() or len(n) > 12:
            return None
        key = f"{m.group(1)}:{n}"
        if len(self._paths) >= _MAX_REMEMBERED:
            self._paths.pop(next(iter(self._paths)))
        self._paths[key] = f"/{m.group(1)}/{m.group(2)}/{m.group(3)}/list?title_no={n}"
        return key

    def _series_url(self, key: str) -> str:
        lang, n = _parse_key(key)
        path = self._paths.get(key)
        # without a pasted URL the series page is reached through the language's episodeList redirect
        return ORIGIN + (path if path else f"/{lang}/episodeList?titleNo={n}")

    # ---- work ------------------------------------------------------------------------------
    def search(
        self, query: str, page: int, *, languages: Sequence[str], content_ratings: Sequence[str] | None = None
    ) -> SearchResult:
        raise SourceError("capability", "WEBTOON search is disallowed by robots.txt")

    def latest(self, page: int, *, ticket: Ticket | None = None) -> SearchResult:
        raise SourceError("capability", "this source has no latest list")

    def get_work(self, source_key: str) -> WorkMeta:
        lang, _ = _parse_key(source_key)
        url = self._series_url(source_key)
        body = self._client().get_text(url, priority=Priority.INTERACTIVE, accept=_HTML)
        doc = h.parse(body)
        title = h.text(doc.css_first("h1.subj")) or h.og(doc, "og:title")
        if not title:
            if any(m in body.lower() for m in _AGE_MARKERS):
                raise SourceError("unavailable", "age gate")
            raise SourceError("parse_error", "WEBTOON series page has no title")
        cover = h.clean_url(h.og(doc, "og:image") or "", url, defaults.WEBTOON_HOSTS)
        return WorkMeta(
            source_key=source_key,
            title=title,
            description=h.og(doc, "og:description"),
            content_type="comic",
            languages=(lang,),
            cover_url=cover,
            source_url=url,
            reading_direction="vertical",
        )

    # ---- catalogue -------------------------------------------------------------------------
    def _link_result(self, key: str, title: str | None = None) -> CatalogResult:
        unit = UnitMeta(
            source_key="series",
            title=title,
            unit_type="one_shot",
            availability="external",
            external_url=self._series_url(key),
        )
        return CatalogResult((unit,), complete=True)

    def list_units(
        self,
        source_key: str,
        language: str,
        *,
        ticket: Ticket | None = None,
        progress: Callable[[Sequence[UnitMeta]], bool] | None = None,
    ) -> CatalogResult:
        lang, n = _parse_key(source_key)
        if self._level == "link":
            return self._link_result(source_key)
        http = self._client()
        head = ticket or Ticket(Priority.INTERACTIVE)
        background = Ticket(Priority.BACKGROUND)
        level: AccessLevel = self._level
        units: list[UnitMeta] = []
        seen: set[str] = set()
        cursor: Any = 0
        complete = stopped = False
        for page in range(1, defaults.WEBTOON_MAX_LIST_PAGES + 1):
            url = (
                f"https://m.webtoons.com/api/v1/webtoon/{n}/episodes"
                f"?pageSize={defaults.WEBTOON_EPISODES_PAGE}&cursor={cursor}"
            )
            try:
                data = http.get_text(
                    url,
                    priority=head if page <= defaults.CATALOG_INTERACTIVE_PAGES else background,
                    accept="application/json",
                )
            except SourceError as e:
                if page == 1 and e.code == "robots_disallowed":
                    return self._link_result(source_key)  # ARCHITECTURE 7.3: the capability is absent
                if page == 1:
                    raise
                break
            result = _result(data)
            eps = result.get("episodeList")
            if not isinstance(eps, list) or not eps:
                complete = True
                break
            batch = []
            for ep in eps:
                u = _unit(ep, level) if isinstance(ep, dict) else None
                if u is not None and u.source_key not in seen:
                    seen.add(u.source_key)
                    batch.append(u)
            units.extend(batch)
            if batch and progress is not None and not progress(tuple(batch)):
                stopped = True
                break
            cursor = result.get("nextCursor")
            if cursor is None:
                complete = True
                break
        return CatalogResult(tuple(units), complete=complete, stopped_early=stopped)

    # ---- pages (not built: O-11) -----------------------------------------------------------
    def page_descriptor(self, unit_key: str, *, ticket: Ticket) -> PageDescriptor:
        raise SourceError("capability", "WEBTOON episodes open on WEBTOON")

    def fetch_page(self, unit_key: str, desc: PageDescriptor, index: int, *, ticket: Ticket) -> FetchedImage:
        raise SourceError("capability", "WEBTOON episodes open on WEBTOON")

    def fetch_cover(self, url: str, *, ticket: Ticket) -> FetchedImage:
        clean = h.clean_url(url, ORIGIN + "/", defaults.WEBTOON_HOSTS)
        if clean is None:
            raise SourceError("forbidden_host", "cover is not on a WEBTOON host")
        host = urlsplit(clean).hostname or ""
        headers = {"Referer": f"{ORIGIN}/"} if host in _IMAGE_HOSTS else {}
        res = self._client().get_bytes(
            clean, priority=ticket, max_bytes=defaults.COVER_MAX_BYTES, headers=headers
        )
        return FetchedImage(res.data, res.media_type)

    def book_file(self, unit_key: str, *, ticket: Ticket | None = None) -> FileRef:
        raise SourceError("capability", "WEBTOON has no book files")

    def fetch_book(self, ref: FileRef, dest: Path, *, max_bytes: int, ticket: Ticket) -> int:
        raise SourceError("capability", "WEBTOON has no book files")


def _result(text: str) -> Mapping[str, Any]:
    import json

    try:
        value = json.loads(text)
    except ValueError as e:
        raise SourceError("parse_error", "WEBTOON episode API returned invalid JSON") from e
    result = value.get("result") if isinstance(value, dict) else None
    if not isinstance(result, dict):
        raise SourceError("parse_error", "WEBTOON episode API has no result")
    return result


def _unit(ep: Mapping[str, Any], level: AccessLevel) -> UnitMeta | None:
    no = ep.get("episodeNo")
    if not isinstance(no, int) or isinstance(no, bool):
        return None
    title = str(ep.get("episodeTitle") or "").strip()
    num = _NUM.search(title)
    season = _SEASON.search(title)
    link = h.clean_url(str(ep.get("viewerLink") or ""), ORIGIN + "/", ("www.webtoons.com",))
    return UnitMeta(
        source_key=str(no),
        title=title or None,
        number=num.group(1) if num else None,
        volume=season.group(1) if season else None,
        published_at=_iso(ep.get("exposureDateMillis")),
        availability=unit_availability(level, locked=_locked(ep)),
        external_url=link,
    )
