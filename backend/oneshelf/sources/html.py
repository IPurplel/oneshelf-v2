"""Safe HTML parsing helpers for 3asq / Noor Book.

Source HTML is untrusted data (API-SEC-008): it is parsed, never executed (no script evaluation, no ``eval``),
size-capped, and every URL taken from it is resolved and filtered against the adapter's own host allowlist.
No network access happens here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode as Node

from oneshelf.core.text import normalize_key
from oneshelf.sources.base import HostClass, SourceError

# Largest HTML document we parse. Not in settings/defaults.py (contract file, not ours to edit); the biggest
# fixture, a 400-chapter list, is 175 KB.
HTML_MAX_BYTES = 8 * 1024 * 1024
JSON_LD_MAX_BYTES = 256 * 1024

_WS = re.compile(r"\s+")


def parse(html: str | bytes, *, max_bytes: int = HTML_MAX_BYTES) -> HTMLParser:
    size = len(html) if isinstance(html, bytes) else len(html.encode("utf-8", errors="replace"))
    if size > max_bytes:
        raise SourceError("too_large", f"HTML document of {size} bytes exceeds {max_bytes}")
    return HTMLParser(html)


def text(node: Node | None) -> str:
    """Visible text of ``node`` with all whitespace (incl. NBSP and newlines) collapsed to single spaces."""
    if node is None:
        return ""
    return _WS.sub(" ", node.text(strip=False).replace("\xa0", " ")).strip()


def _host_allowed(host: str, allowed: Sequence[str]) -> bool:
    host = host.lower()
    for pattern in allowed:
        p = pattern.lower()
        if p.startswith("*."):
            if host.endswith(p[1:]) and len(host) > len(p) - 1:
                return True
        elif host == p:
            return True
    return False


def attr_url(node: Node | None, name: str, base: str, allowed_hosts: Sequence[str]) -> str | None:
    """``node``'s attribute as an absolute ``https`` URL on one of ``allowed_hosts``, else None.

    Leading/trailing whitespace is stripped (3asq emits ``src=" https://…"``); relative and
    protocol-relative references are resolved against ``base``.
    """
    if node is None:
        return None
    raw = node.attributes.get(name)
    if not raw or not raw.strip():
        return None
    return clean_url(raw, base, allowed_hosts)


def clean_url(raw: str, base: str, allowed_hosts: Sequence[str]) -> str | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        parts = urlsplit(urljoin(base, raw))
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    if not _host_allowed(parts.hostname, allowed_hosts):
        return None
    return parts.geturl()


def og(doc: HTMLParser, prop: str) -> str | None:
    for meta in doc.css("meta"):
        if meta.attributes.get("property") == prop:
            value = (meta.attributes.get("content") or "").strip()
            return value or None
    return None


def _walk(value: Any, type_: str) -> dict[str, Any] | None:
    if isinstance(value, dict):
        t = value.get("@type")
        if t == type_ or (isinstance(t, list) and type_ in t):
            return value
        for key in ("@graph", "mainEntity"):
            if key in value:
                found = _walk(value[key], type_)
                if found is not None:
                    return found
    elif isinstance(value, list):
        for item in value:
            found = _walk(item, type_)
            if found is not None:
                return found
    return None


def json_ld(doc: HTMLParser, type_: str, *, max_bytes: int = JSON_LD_MAX_BYTES) -> dict[str, Any] | None:
    """First JSON-LD object of ``@type`` ``type_``; invalid or oversize blocks are skipped."""
    for script in doc.css('script[type="application/ld+json"]'):
        raw = script.text(strip=False)
        if len(raw.encode("utf-8", errors="replace")) > max_bytes:
            continue
        try:
            value = json.loads(raw)
        except ValueError:
            continue
        found = _walk(value, type_)
        if found is not None:
            return found
    return None


def normalize_title(s: str) -> str:
    """Comparable form of a title (Arabic folding, case, spacing); never for display."""
    return normalize_key(s)


def build_host_classes(
    hosts: Sequence[str], spec: Mapping[str, Mapping[str, object]]
) -> tuple[HostClass, ...]:
    """HostClass tuple from a ``settings.defaults`` class table (the only place budgets are declared).

    A class entry may carry its own ``hosts`` (phase-2 sources whose classes sit on different hosts); otherwise
    every class uses ``hosts``."""
    out: list[HostClass] = []
    for name, cfg in spec.items():
        kw: dict[str, Any] = dict(cfg)
        own = kw.pop("hosts", None)
        out.append(HostClass(name=name, hosts=tuple(own if own is not None else hosts), **kw))
    return tuple(out)
