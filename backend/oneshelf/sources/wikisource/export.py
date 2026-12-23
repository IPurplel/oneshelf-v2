"""Reading the Wikimedia content export: run listing, checksum file and the (bz2) XML.

The layout and the XML schema used here were NOT checked against real files (ledger section 8). The XML reader
ignores namespaces and unknown elements, so a newer export schema version does not break it by itself.
"""

from __future__ import annotations

import bz2
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO
from xml.etree.ElementTree import Element

from defusedxml import ElementTree  # type: ignore[import-untyped]  # no stubs; same as Gutenberg

_RUN = re.compile(r'href="(?:[^"]*/)?(\d{4}-\d{2}-\d{2})/"')
_SUM = re.compile(r"^([0-9a-f]{64})[ \t]+\*?(\S+)$", re.MULTILINE)
_REDIRECT = ("#redirect", "#تحويل")


@dataclass(frozen=True)
class Page:
    id: int
    title: str
    text: str
    scan: bool = False  # a page of the Page namespace (the text of one scanned leaf)


def runs(listing: str) -> list[str]:
    """Run dates in the directory listing, newest first."""
    return sorted(set(_RUN.findall(listing)), reverse=True)


def parts(sums: str, run: str, db: str) -> list[tuple[str, str]]:
    """``(file name, sha256)`` of the XML parts of ``run``; anything with another name is ignored."""
    name = re.compile(rf"{re.escape(db)}-{re.escape(run)}-p\d+p\d+\.xml\.bz2")
    return sorted((n, d) for d, n in _SUM.findall(sums) if name.fullmatch(n))


class _Capped:
    """Caps the decompressed size (bz2 bomb)."""

    def __init__(self, raw: IO[bytes], max_bytes: int) -> None:
        self._raw, self._left = raw, max_bytes

    def read(self, n: int = -1) -> bytes:
        data = self._raw.read(n)
        self._left -= len(data)
        if self._left < 0:
            raise ValueError("export is larger than the cap")
        return data


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def pages(
    path: Path | IO[bytes],
    *,
    max_bytes: int,
    work_namespaces: tuple[str, ...],
    scan_names: tuple[str, ...],
    default_scan_ns: str,
) -> Iterator[Page]:
    """Work-namespace and Page-namespace, non-redirect pages, one at a time (the tree is cleared as it
    goes). The number of the Page namespace is taken from ``<siteinfo>``."""
    scan_ns = default_scan_ns
    with bz2.open(path, "rb") as fh:
        root: Element | None = None
        source = _Capped(fh, max_bytes)
        # an export has no DTD; refusing it in the parser (any encoding) keeps entity attacks out
        for event, el in ElementTree.iterparse(source, events=("start", "end"), forbid_dtd=True):
            if root is None:
                root = el
            if event == "end" and _local(el.tag) == "namespaces":
                scan_ns = next((n.get("key", "") for n in el if n.text in scan_names), default_scan_ns)
            if event != "end" or _local(el.tag) != "page":
                continue
            fields = {_local(c.tag): c for c in el}
            revisions = [c for c in el if _local(c.tag) == "revision"]
            ns, title, pid = (fields.get(k) for k in ("ns", "title", "id"))
            if (
                ns is not None
                and (ns.text in work_namespaces or ns.text == scan_ns)
                and "redirect" not in fields
                and title is not None
                and pid is not None
                and revisions
            ):
                text = next((c.text or "" for c in revisions[-1] if _local(c.tag) == "text"), "")
                if text and not text.lstrip().lower().startswith(_REDIRECT):
                    yield Page(int(pid.text or 0), (title.text or "").strip(), text, ns.text == scan_ns)
            root.clear()
