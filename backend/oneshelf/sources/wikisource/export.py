"""Reading the Wikimedia content export: run listing, checksum file and the (bz2) XML.

The layout and the XML schema used here were NOT checked against real files (ledger section 8). The XML reader
ignores namespaces and unknown elements, so a newer export schema version does not break it by itself.
"""

from __future__ import annotations

import bz2
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO

_RUN = re.compile(r'href="(\d{4}-\d{2}-\d{2})/"')
_SUM = re.compile(r"^([0-9a-f]{64})[ \t]+\*?(\S+)$", re.MULTILINE)
_REDIRECT = ("#redirect", "#تحويل")


@dataclass(frozen=True)
class Page:
    id: int
    title: str
    text: str


def runs(listing: str) -> list[str]:
    """Run dates in the directory listing, newest first."""
    return sorted(set(_RUN.findall(listing)), reverse=True)


def parts(sums: str, run: str) -> list[tuple[str, str]]:
    """``(file name, sha256)`` of the XML parts of ``run``; anything with another name is ignored."""
    name = re.compile(rf"arwikisource-{re.escape(run)}-p\d+p\d+\.xml\.bz2")
    return sorted((n, d) for d, n in _SUM.findall(sums) if name.fullmatch(n))


class _Guard:
    """Caps the decompressed size and refuses a DTD (an export has none; entities are an attack)."""

    def __init__(self, raw: IO[bytes], max_bytes: int) -> None:
        self._raw, self._left, self._tail = raw, max_bytes, b""

    def read(self, n: int = -1) -> bytes:
        data = self._raw.read(n)
        self._left -= len(data)
        if self._left < 0:
            raise ValueError("export is larger than the cap")
        seen = self._tail + data
        if b"<!DOCTYPE" in seen or b"<!ENTITY" in seen:
            raise ValueError("export carries a DTD")
        self._tail = seen[-16:]
        return data


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def pages(path: Path, *, max_bytes: int) -> Iterator[Page]:
    """Main-namespace, non-redirect pages, one at a time (the tree is cleared as it goes)."""
    with bz2.open(path, "rb") as fh:
        root: ET.Element | None = None
        source = _Guard(fh, max_bytes)  # refuses a DTD, so no entity attacks reach the parser
        for event, el in ET.iterparse(source, events=("start", "end")):  # noqa: S314
            if root is None:
                root = el
            if event != "end" or _local(el.tag) != "page":
                continue
            fields = {_local(c.tag): c for c in el}
            revisions = [c for c in el if _local(c.tag) == "revision"]
            ns, title, pid = (fields.get(k) for k in ("ns", "title", "id"))
            if (
                ns is not None
                and ns.text == "0"
                and "redirect" not in fields
                and title is not None
                and pid is not None
                and revisions
            ):
                text = next((c.text or "" for c in revisions[-1] if _local(c.tag) == "text"), "")
                if text and not text.lstrip().lower().startswith(_REDIRECT):
                    yield Page(int(pid.text or 0), (title.text or "").strip(), text)
            root.clear()
