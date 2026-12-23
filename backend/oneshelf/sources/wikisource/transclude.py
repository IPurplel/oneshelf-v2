"""ProofreadPage transclusion, resolved while the index is built.

A main page may hold no text of its own, only ``<pages index="X.pdf" from="3" to="9" />``: the text is in the
Page namespace, one wiki page per scanned leaf (``صفحة:X.pdf/3``). Only the ``<pages>`` tag (``from``, ``to``,
``include``, ``exclude``, ``onlysection``, ``fromsection``, ``tosection``) and the plain ``{{صفحة:...}}`` form
(with the names the wiki gives that namespace) are resolved. A leaf's text is never expanded again, so there is no recursion. Lookups and output are bounded,
and every regex pass is linear.
"""

from __future__ import annotations

import re
import sqlite3
import zlib
from collections.abc import Iterator
from functools import lru_cache
from itertools import islice

from oneshelf.settings import defaults

_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_NOINCLUDE = re.compile(r"<noinclude\s*>.*?(?:</noinclude\s*>|\Z)", re.DOTALL | re.IGNORECASE)
_INCLUDEONLY = re.compile(r"</?includeonly\s*>", re.IGNORECASE)
_PAGES_TAG = r"<pages\b(?P<attrs>[^<>]*)>(?:\s*</pages\s*>)?"
_ATTR = re.compile(r"""(?<![A-Za-z])([A-Za-z]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'/>]+))""")
# every run is bounded: two unbounded runs of spaces side by side would backtrack quadratically
_SECTION = re.compile(
    r"""<section\s{1,9}(begin|end)\s{0,9}=\s{0,9}["']?([^"'/<>]{0,200})["']?\s{0,9}/?>""", re.IGNORECASE
)
_NOT_IN_A_NAME = re.compile(r"""["'/<>]""")
_RANGE = re.compile(r"\s*(\d{1,6})\s*(?:-\s*(\d{1,6})\s*)?")


@lru_cache
def _transclusion(names: tuple[str, ...]) -> re.Pattern[str]:
    """The two forms; ``names`` are those of the Page namespace (none: the wiki has no scans)."""
    space = "|".join(re.escape(n) for n in names) or r"(?!)"
    plain = rf"\{{\{{[ \t]*(?::[ \t]*)?(?:{space})[ \t]*:(?P<page>[^{{}}|\n]+)\}}\}}"
    return re.compile(f"{_PAGES_TAG}|{plain}", re.IGNORECASE)


def body(text: str) -> str:
    """What a Page-namespace page transcludes: without its running header and footer (``noinclude``), and with
    ``## name ##`` section markers written as ``<section>`` tags."""
    return _hash_sections(_INCLUDEONLY.sub("", _NOINCLUDE.sub("", _COMMENT.sub("", text)))).strip()


def _section_name(s: str) -> str:
    return _NOT_IN_A_NAME.sub("", s).strip()


def _hash_sections(text: str) -> str:
    """ProofreadPage's short form: a ``## name ##`` line starts a section, which ends at the next such line or
    at the end of the page."""
    if "##" not in text:
        return text
    out: list[str] = []
    current = ""
    for line in text.split("\n"):
        s = line.strip()
        if len(s) > 4 and len(s) <= 204 and s.startswith("##") and s.endswith("##"):
            name = _section_name(s[2:-2]) if s[2] != "#" and s[-3] != "#" else ""
            if name:
                if current:
                    out.append(f'<section end="{current}"/>')
                out.append(f'<section begin="{name}"/>')
                current = name
                continue
        out.append(line)
    if current:
        out.append(f'<section end="{current}"/>')
    return "\n".join(out)


def _name(s: str) -> str:
    s = " ".join(s.replace("_", " ").split())
    return s[:1].upper() + s[1:]


def scan_key(title: str) -> str:
    """``صفحة:X.pdf/3`` -> ``X.pdf/3``."""
    return _name(title.split(":", 1)[-1])


def _ranges(spec: str) -> list[tuple[int, int]]:
    found = (_RANGE.fullmatch(part) for part in spec.split(","))
    return [(int(m[1]), int(m[2] or m[1])) for m in found if m]


def _leaves(db: sqlite3.Connection, index: str, attrs: dict[str, str]) -> Iterator[str]:
    """The keys of the leaves a tag names, each once, in page order (as ProofreadPage does); missing leaves are
    not looked up past the last one there is. A key's number may be in the wiki's own digits (``X.pdf/۱۲``)."""
    spans = _ranges(attrs.get("include", ""))[: defaults.WIKISOURCE_TAG_MAX_PAGES]
    first, last = _ranges(attrs.get("from", "")), _ranges(attrs.get("to", ""))
    if first or last:
        start = first[0][0] if first else 1
        spans.append((start, last[0][0] if last else 999_999))
    if not spans:
        return
    # "0" is the character after "/", so this is every title that starts with "index/"
    rows = db.execute("SELECT title FROM scans WHERE title >= ? AND title < ?", (f"{index}/", f"{index}0"))
    tails = (str(r[0])[len(index) + 1 :] for r in rows)
    present = {int(t): t for t in tails if t.isdecimal() and len(t) <= 6}
    excluded = _ranges(attrs.get("exclude", ""))[: defaults.WIKISOURCE_TAG_MAX_PAGES]
    for n in sorted(present):  # each leaf is tested once
        if any(a <= n <= b for a, b in spans) and not any(x <= n <= y for x, y in excluded):
            yield f"{index}/{present[n]}"


def _marks(text: str, kind: str, name: str) -> list[re.Match[str]]:
    return [m for m in _SECTION.finditer(text) if m[1].lower() == kind and m[2].strip() == name]


def _only(text: str, name: str) -> str:
    """The parts of a leaf inside section ``name``; nothing when it has no such section."""
    begins = _marks(text, "begin", name)
    if not begins:
        return ""
    ends = _marks(text, "end", name)
    out: list[str] = []
    done = 0
    for b in begins:
        if b.start() < done:
            continue
        stop = next((e.start() for e in ends if e.start() >= b.end()), len(text))
        out.append(text[b.end() : stop])
        done = stop
    return "\n".join(out)


def _cut(text: str, start: str, stop: str) -> str:
    """From section ``start`` and up to the end of section ``stop``, where those markers exist."""
    begins = _marks(text, "begin", start) if start else []
    ends = _marks(text, "end", stop) if stop else []
    a = begins[0].end() if begins else 0
    b = ends[-1].start() if ends and ends[-1].start() >= a else len(text)
    return text[a:b]


def _leaf(db: sqlite3.Connection, key: str) -> str | None:
    row = db.execute("SELECT body FROM scans WHERE title = ?", (key,)).fetchone()
    return None if row is None else zlib.decompress(row[0]).decode()


def expand(db: sqlite3.Connection, text: str, names: tuple[str, ...] = ("صفحة", "Page")) -> str:
    """``text`` with its transclusions replaced by the text of the leaves in the ``scans`` table of ``db``.
    ``names``: what the wiki calls the Page namespace."""
    if "<pages" not in text and "{{" not in text:
        return text
    pages_left = defaults.WIKISOURCE_TRANSCLUDE_MAX_PAGES
    bytes_left = defaults.WIKISOURCE_EXPANDED_MAX_BYTES

    def take(key: str) -> str | None:
        nonlocal pages_left, bytes_left
        if pages_left <= 0 or bytes_left <= 0:
            return None
        leaf = _leaf(db, key)
        if leaf is None:
            return None
        pages_left -= 1
        bytes_left -= len(leaf.encode())
        return leaf if bytes_left >= 0 else None

    def replace(m: re.Match[str]) -> str:
        if m["page"] is not None:
            leaf = take(_name(m["page"]))
            return "" if leaf is None else f"\n{leaf}\n"
        attrs = {a[1].lower(): (a[2] or a[3] or a[4] or "").strip() for a in _ATTR.finditer(m["attrs"])}
        index = _name(attrs.get("index", ""))
        if not index:
            return ""
        keys = list(islice(_leaves(db, index, attrs), min(defaults.WIKISOURCE_TAG_MAX_PAGES, pages_left)))
        out: list[str] = []
        for i, key in enumerate(keys):
            leaf = take(key)
            if leaf is None:
                break
            if only := _section_name(attrs.get("onlysection", "")):
                leaf = _only(leaf, only)
            else:
                leaf = _cut(
                    leaf,
                    _section_name(attrs.get("fromsection", "")) if i == 0 else "",
                    _section_name(attrs.get("tosection", "")) if i == len(keys) - 1 else "",
                )
            out.append(leaf)
        return "\n" + "\n".join(out) + "\n"

    return _transclusion(names).sub(replace, _COMMENT.sub("", text))
