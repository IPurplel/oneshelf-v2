"""Reading the Wikimedia content export: run listing, checksum file and the (bz2) XML.

The layout and the XML schema used here were NOT checked against real files (ledger section 8). The XML reader
ignores namespaces and unknown elements, so a newer export schema version does not break it by itself.
"""

from __future__ import annotations

import bz2
import re
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO
from xml.etree.ElementTree import Element

from defusedxml import ElementTree  # type: ignore[import-untyped]  # no stubs; same as Gutenberg

from oneshelf.settings import defaults

_RUN = re.compile(r'href="(?:[^"]*/)?(\d{4}-\d{2}-\d{2})/"')
_SUM = re.compile(r"^([0-9a-f]{64})[ \t]+\*?(\S+)$", re.MULTILINE)
_REDIRECT = ("#redirect", "#تحويل")
# written literally only where a page element opens: a "<" in a title or in wikitext is escaped
_PAGE_TAG = b"<page>"
_READ_BYTES = 256 * 1024  # compressed, per read
_OUT_BYTES = 1024 * 1024  # decompressed, held at once


@dataclass(frozen=True)
class Position:
    """Where to take a part up again: the bz2 stream that starts at byte ``offset`` of the file (``bytes`` of
    XML lie before it), passing over the first ``skip`` pages that open from there on. A file of one stream has
    only offset 0: it is decompressed again, but what is passed over is not parsed."""

    offset: int
    skip: int
    bytes: int


@dataclass(frozen=True)
class Page:
    id: int
    title: str
    text: str
    scan: bool = False  # a page of the Page namespace (the text of one scanned leaf)
    position: Position | None = field(default=None, compare=False)  # where the pages after this one begin


def runs(listing: str) -> list[str]:
    """Run dates in the directory listing, newest first."""
    return sorted(set(_RUN.findall(listing)), reverse=True)


def parts(sums: str, run: str, db: str) -> list[tuple[str, str]]:
    """``(file name, sha256)`` of the XML parts of ``run``; anything with another name is ignored."""
    name = re.compile(rf"{re.escape(db)}-{re.escape(run)}-p\d+p\d+\.xml\.bz2")
    return sorted((n, d) for d, n in _SUM.findall(sums) if name.fullmatch(n))


def _chunks(raw: IO[bytes], offset: int) -> Iterator[tuple[int, bytes]]:
    """``(byte at which its bz2 stream starts, decompressed bytes)`` from the stream at ``offset`` on. As in
    ``bz2.open``, a file is any number of streams and what follows the last one is ignored."""
    raw.seek(offset)
    data, first = b"", True
    while True:
        data = data or raw.read(_READ_BYTES)
        if not data:
            return
        stream = bz2.BZ2Decompressor()
        start, fed = offset, 0
        while not stream.eof:
            if stream.needs_input:
                data = data or raw.read(_READ_BYTES)
                if not data:
                    raise EOFError("compressed file ended before the end-of-stream marker was reached")
            fed += len(data)
            try:
                out = stream.decompress(data, _OUT_BYTES)
            except OSError:
                if first or fed > len(data) or data.startswith(b"BZh"):
                    raise
                return  # not another stream
            data = b""
            if out:
                yield start, out
        data = stream.unused_data
        offset = start + fed - len(data)
        first = False


def _header(raw: IO[bytes]) -> bytes:
    """What the export holds before its first page: the root element's start and ``<siteinfo>``."""
    head = b""
    for _, chunk in _chunks(raw, 0):
        head += chunk
        if (at := head.find(_PAGE_TAG)) >= 0:
            return head[:at]
        if len(head) > defaults.WIKISOURCE_XML_HEADER_MAX_BYTES:
            break
    raise ValueError("no page in the export")


class _Source:
    """The XML as the parser reads it. Caps the decompressed size (bz2 bomb) and notes, for each page element
    handed on, the position after it. From a ``Position`` it gives the header and then the XML from the first
    page not passed over."""

    def __init__(
        self, raw: IO[bytes], max_bytes: int, start: Position | None, check: Callable[[], None]
    ) -> None:
        self.after: deque[Position] = deque()
        self._max, self._check = max_bytes, check
        self._pending = _header(raw) if start is not None else b""
        start = start or Position(0, 0, 0)
        self._skip = start.skip
        self._passing = start.skip > 0  # nothing is handed on until the first page not passed over opens
        self._stream, self._before, self._size = start.offset, start.bytes, 0  # of the stream being read
        self._count, self._stream_of_count = 0, start.offset  # pages that opened in one stream
        self._tail: list[tuple[int, int, bytes]] = []  # the last bytes, for a tag cut in two
        self._chunks = _chunks(raw, start.offset)

    def read(self, n: int = -1) -> bytes:
        if self._pending:
            out, self._pending = self._pending, b""
            return out
        for stream, chunk in self._chunks:
            self._check()
            if stream != self._stream:
                self._before += self._size
                self._stream, self._size = stream, 0
            self._size += len(chunk)
            if self._before + self._size > self._max:
                raise ValueError("export is larger than the cap")
            if out := self._scan(chunk):
                return out
        if self._passing:  # no page is left: close the root that the header opened
            self._passing = False
            return b"</mediawiki>"
        return b""

    def _scan(self, chunk: bytes) -> bytes:
        """Count the pages that open here; the bytes to hand on (none while passing over pages)."""
        pieces = [*self._tail, (self._stream, self._before, chunk)]
        held = sum(len(p[2]) for p in pieces[:-1])
        data = b"".join(p[2] for p in pieces)
        first = None  # where the handing on starts
        at = data.find(_PAGE_TAG)
        index, end = 0, len(pieces[0][2])
        while at >= 0:
            while at >= end:  # the tag belongs to the stream that holds its first byte
                index += 1
                end += len(pieces[index][2])
            stream, before, _ = pieces[index]
            if stream != self._stream_of_count:
                self._stream_of_count, self._count = stream, 0
            self._count += 1
            if self._skip:
                self._skip -= 1
            else:
                self.after.append(Position(stream, self._count, before))
                if first is None:
                    first = at
            at = data.find(_PAGE_TAG, at + len(_PAGE_TAG))
        keep = len(_PAGE_TAG) - 1
        self._tail = []
        for stream, before, piece in reversed(pieces):
            if keep <= 0:
                break
            self._tail.insert(0, (stream, before, piece[-keep:]))
            keep -= len(piece[-keep:])
        if not self._passing:
            return data[held:]
        if first is None:
            return b""
        self._passing = False
        return data[first:]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def pages(
    path: Path | IO[bytes],
    *,
    max_bytes: int,
    work_namespaces: tuple[str, ...],
    scan_names: tuple[str, ...],
    default_scan_ns: str,
    start: Position | None = None,
    check: Callable[[], None] = lambda: None,
) -> Iterator[Page]:
    """Work-namespace and Page-namespace, non-redirect pages, one at a time (the tree is cleared as it
    goes). The number of the Page namespace is taken from ``<siteinfo>``. ``start`` is the ``position`` of a
    page read earlier from the same file; ``check`` is called as the file is read and may raise."""
    scan_ns = default_scan_ns
    with path.open("rb") if isinstance(path, Path) else nullcontext(path) as fh:
        root: Element | None = None
        source = _Source(fh, max_bytes, start, check)
        # an export has no DTD; refusing it in the parser (any encoding) keeps entity attacks out
        for event, el in ElementTree.iterparse(source, events=("start", "end"), forbid_dtd=True):
            if root is None:
                root = el
            if event == "end" and _local(el.tag) == "namespaces":
                scan_ns = next((n.get("key", "") for n in el if n.text in scan_names), default_scan_ns)
            if event != "end" or _local(el.tag) != "page":
                continue
            position = source.after.popleft() if source.after else None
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
                    name = (title.text or "").strip()
                    yield Page(int(pid.text or 0), name, text, ns.text == scan_ns, position)
            root.clear()
