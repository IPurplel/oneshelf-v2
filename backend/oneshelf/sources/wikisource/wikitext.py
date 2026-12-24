"""Wikitext -> plain text blocks. Source text is untrusted data: nothing is expanded or executed, templates
that are not on the short list below are dropped (inside a verse template they are reduced to their last
positional argument), and the output carries no markup (the EPUB writer escapes it).
Every pass is linear, so unbalanced markup cannot make it slow.

Block kinds: ``h2``..``h4`` heading, ``p`` paragraph, ``li`` list item, ``v`` verse line, ``vb`` stanza break.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass

from oneshelf.sources.wikisource import mathtext

_POEM_ON, _POEM_OFF, _VERSE = "\x01", "\x02", "\x03"
# formulas and code, kept out of the way of every other rule: a placeholder with an index until the text is written
_HELD = re.compile("\x04([0-9]+)\x05")
_ISOLATED = "\u2066{}\u2069"  # left to right by itself, also inside Arabic text
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9]*)(?=[\s/>])([^<>]*)>")
_DROP_WITH_CONTENT = frozenset(
    {"ref", "script", "style", "gallery", "includeonly", "timeline", "templatestyles", "score"}
)
_MATH = frozenset({"math", "chem", "ce"})
_CODE = frozenset({"syntaxhighlight", "source", "pre"})
_CODE_MAX_LINES = 5000
_EXT_LINK = re.compile(r"\[(?:https?:)?//[^\s\[\]]*[ \t]*([^\[\]\n]*)\]")
_QUOTES = re.compile(r"'{2,}")
_MAGIC = re.compile(r"__(?:[A-Z]+|[\u0620-\u064a]+)__")  # __NOTOC__, __لافهرس__; not Python's __init__
_SPACE = re.compile(r"[ \t\u00a0]+")
_HEADER_CELL = re.compile(r"\|\||!!")
_MAX_DEPTH = 40
_HEMISTICH = "\u2003\u2003"
_LIST_MARKS = ":*#; "
_HIDDEN_NS = frozenset({"ملف", "صورة", "تصنيف", "file", "image", "category"})
_AUTHOR_PARAMS = frozenset({"مؤلف", "المؤلف", "author"})
_NAME_GAP = re.compile(r"[\s_]+")
_NAME_MAX_CHARS = 64  # how much of an enclosing template is looked at for its name


@dataclass(frozen=True)
class Dialect:
    """The templates of one wiki that carry text. Names are lower case, without spaces or underscores."""

    one_verse: frozenset[str] = frozenset()  # one verse, its arguments the hemistichs
    rows: str = ""  # one verse per line, the hemistichs split by ``\\``
    pairs: str = ""  # one hemistich per argument
    lines: frozenset[str] = frozenset()  # one verse per line of its arguments
    keep_last: frozenset[str] = frozenset()  # reduced to their last positional argument
    keep_first: frozenset[str] = frozenset()  # reduced to their first
    text_params: frozenset[str] = (
        frozenset()
    )  # named arguments that hold a template's text, whatever its name
    author_params: frozenset[str] = frozenset()
    disambig: frozenset[str] = frozenset()
    hidden_ns: frozenset[str] = frozenset()  # localized File and Category names, lower case

    @property
    def verse(self) -> frozenset[str]:
        return self.one_verse | self.lines | {n for n in (self.rows, self.pairs) if n}


# Verse templates (ledger section 8). ``بيت``: one verse. ``أبيات``: rows. ``قصيدة1``: pairs.
ARABIC = Dialect(
    one_verse=frozenset({"بيت", "بيتشعر"}),
    rows="أبيات",
    pairs="قصيدة1",
    keep_last=frozenset({"مركز", "وسط", "توسيط", "center"}),
    author_params=frozenset({"مؤلف", "المؤلف", "author"}),
    disambig=frozenset({"توضيح", "صفحة توضيح", "disambig"}),
)
# English Wikisource and Wikibooks. ``hws`` (start of a word split over two scans) shows the whole word and
# ``hwe`` (its end) nothing, as ProofreadPage does when it transcludes.
ENGLISH = Dialect(
    lines=frozenset({"ppoem"}),
    keep_last=frozenset(
        {
            "center",
            "c",
            "blockcenter",
            "sc",
            "smallcaps",
            "larger",
            "x-larger",
            "xx-larger",
            "xxx-larger",
            "smaller",
            "x-smaller",
            "fine",
            "uc",
            "b",
            "bold",
            "i",
            "italic",
            "nowrap",
            "right",
            "floatright",
            "hws",
            "math",
            "mvar",
            "font",
            "color",
            "lang",
            "w",
        }
    ),
    keep_first=frozenset({"di", "dropinitial", "dropcap", "sic", "ipa"}),
    author_params=frozenset({"author", "override_author"}),
    disambig=frozenset({"disambig", "disambiguation", "versions", "translations"}),
)


@dataclass(frozen=True)
class Parsed:
    blocks: list[tuple[str, str]]
    author: str | None
    links: list[str]  # link targets in order (used to order sub-pages)
    disambiguation: bool


def _held_code(body: str, attrs: str, literal: bool, hold: Callable[[str], str]) -> str:
    """Code keeps its lines and their indentation."""
    lines = (body if literal else html.unescape(body)).expandtabs(4).split("\n")
    if len(lines) == 1 and "inline" in attrs:
        return hold(lines[0].strip())
    shown = []
    for line in lines[:_CODE_MAX_LINES]:
        bare = line.strip()
        if bare:
            indent = "\u00a0" * (len(line) - len(line.lstrip()))
            shown.append(f"\n{_VERSE}{hold(indent + bare)}")
    return "".join(shown) + "\n"


def _strip_tags(text: str, hold: Callable[[str], str]) -> str:
    out: list[str] = []
    pos, start, skipping, attrs = 0, 0, "", ""
    for m in _TAG.finditer(text):
        if not skipping:
            out.append(text[pos : m.start()])
        pos = m.end()
        closing, name, rest = m.group(1), m.group(2).lower(), m.group(3)
        if skipping:
            if closing and name == skipping:
                body = text[start : m.start()]
                if name in _MATH:
                    formula = mathtext.to_text(html.unescape(body))
                    out.append(hold(formula) if formula else "")
                elif name in _CODE:
                    out.append(_held_code(body, attrs, name != "pre", hold))
                skipping = ""
        elif name in _DROP_WITH_CONTENT or name in _MATH or name in _CODE:
            if not closing and not rest.rstrip().endswith("/"):
                skipping, attrs, start = name, rest, m.end()
        elif name == "br":
            out.append("\n")
        elif name == "poem":
            out.append(f"\n{_POEM_OFF if closing else _POEM_ON}\n")
    if not skipping:
        out.append(text[pos:])
    return "".join(out)


def _template_name(body: str, dialect: Dialect) -> str:
    name = _NAME_GAP.sub("", body.split("|", 1)[0]).lower()
    # Sub-templates such as ``أبيات/ملعب`` (Imru' al-Qais's mu'allaqa) take the same rows as ``أبيات``.
    return dialect.rows if dialect.rows and name.startswith(dialect.rows + "/") else name


def _verses(name: str, args: list[str], dialect: Dialect) -> list[list[str]]:
    """The hemistichs of each verse of a verse template, from its positional arguments."""
    if name == dialect.rows:
        return [row.split("\\\\") for arg in args for row in arg.split("\n")]
    if name in dialect.lines:
        return [[row] for arg in args for row in arg.split("\n")]
    if name == dialect.pairs:
        halves = [a for a in args if a]
        return [halves[i : i + 2] for i in range(0, len(halves), 2)]
    return [args]


def _nested(text: str, opener: str, closer: str, render: Callable[[str, list[str]], str]) -> str:
    """Replace every ``opener … closer`` pair, innermost first. Unmatched markers are dropped. ``render`` gets
    the pair's body and the start of each pair around it (its text up to the first pair inside)."""
    stack: list[list[str]] = [[]]
    for tok in re.split(f"({re.escape(opener)}|{re.escape(closer)})", text):
        if tok == opener:
            if len(stack) <= _MAX_DEPTH:
                stack.append([])
        elif tok == closer:
            if len(stack) > 1:
                body = "".join(stack.pop())
                outer = [frame[0] for frame in stack[1:] if frame]
                stack[-1].append(render(body, outer))
        else:
            stack[-1].append(tok)
    return "".join("".join(part) for part in stack)


def parse(wikitext: str, dialect: Dialect = ARABIC) -> Parsed:
    author: list[str] = []
    links: list[str] = []
    disambiguation: list[bool] = []
    held: list[str] = []

    def hold(s: str) -> str:
        held.append(_ISOLATED.format(_CTRL.sub("", s)))
        return f"\x04{len(held) - 1}\x05"

    def link(body: str, outer: list[str]) -> str:
        parts = body.split("|")
        target = parts[0].strip()
        space, colon, _ = target.partition(":")
        if colon and space.strip().lower() in _HIDDEN_NS | dialect.hidden_ns:
            return ""
        links.append(target)
        label = parts[-1].strip() if len(parts) > 1 else ""
        return label or target.lstrip("/:").rstrip("/")

    def template(body: str, outer: list[str]) -> str:
        parts = body.split("|")
        name = _template_name(body, dialect)
        positional: list[str] = []
        texts: list[str] = []
        for part in parts[1:]:
            key, eq, value = part.partition("=")
            # a poem's text may hold "=": what spans lines or hemistichs is not a parameter name
            if not eq or (name in dialect.verse and ("\n" in key.strip() or "\\\\" in key)):
                positional.append(part.strip())
            elif key.strip().isdigit():
                positional.append(value.strip())
            elif key.strip() in dialect.text_params:
                texts.append(value.strip())
            elif key.strip().lower() in dialect.author_params and value.strip():
                author.append(value.strip())
        if name in dialect.disambig:
            disambiguation.append(True)
        if name in dialect.verse:
            out: list[str] = []
            for verse in _verses(name, positional, dialect):
                line = _HEMISTICH.join(h for h in (p.strip() for p in verse) if h)
                if line:
                    out.append(f"\n{_VERSE}{line}")
            return "".join(out) + "\n"
        if texts:
            return "\n".join(texts)
        in_verse = any(_template_name(o[:_NAME_MAX_CHARS], dialect) in dialect.verse for o in outer)
        if positional and name in dialect.keep_first:
            return positional[0]
        if positional and (name in dialect.keep_last or in_verse):
            return positional[-1]
        # a box round a formula or a listing: what it holds is shown, its settings are not
        return "\n".join(v for v in (p.partition("=")[2] or p for p in parts[1:]) if _HELD.search(v))

    text = _CTRL.sub("", wikitext.replace("\r\n", "\n"))
    text = _strip_tags(_COMMENT.sub("", text), hold)
    text = _nested(text, "[[", "]]", link)
    text = _nested(text, "{{", "}}", template)
    text = _EXT_LINK.sub(lambda m: m.group(1), text)
    text = _MAGIC.sub("", _QUOTES.sub("", text))
    name = _clean(_HELD.sub("", author[0])) if author else ""
    return Parsed(_blocks(text, held), name or None, links, bool(disambiguation))


def to_blocks(wikitext: str, dialect: Dialect = ARABIC) -> list[tuple[str, str]]:
    return parse(wikitext, dialect).blocks


def _tidy(s: str) -> str:
    return _SPACE.sub(" ", _CTRL.sub("", html.unescape(s)))


def _clean(s: str) -> str:
    return _tidy(s).strip(" ")


def _blocks(text: str, held: list[str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    para: list[str] = []
    poem = False
    table = 0

    def add(kind: str, s: str) -> None:
        # [text, index, text, index, …]: what is held goes in as it is, after the text around it is cleaned
        cut = _HELD.split(s)
        s = "".join(held[int(c)] if i % 2 else _tidy(c) for i, c in enumerate(cut)).strip(" ")
        if s:
            out.append((kind, s))

    def end_para() -> None:
        if para:
            add("p", " ".join(para))
            para.clear()

    for raw in text.split("\n"):
        line = raw.strip()
        if line in (_POEM_ON, _POEM_OFF):
            end_para()
            poem = line == _POEM_ON
            out.append(("vb", ""))
        elif line.lstrip(_LIST_MARKS).startswith("{|"):  # an indented table is a table
            end_para()
            table += 1
        elif table and line.startswith("|}"):
            end_para()
            table -= 1
        elif table and line.startswith("|-"):
            end_para()
        elif table and line.startswith(("|", "!")):
            end_para()
            cells = line.lstrip("|!+")
            for cell in _HEADER_CELL.split(cells) if line[0] == "!" else cells.split("||"):
                add("v" if poem else "p", cell.rsplit("|", 1)[-1])
        elif line.startswith(_VERSE):
            end_para()
            add("v", line.lstrip(_VERSE))
        elif not line:
            end_para()
            if poem:
                out.append(("vb", ""))
        elif line.startswith("==") and line.endswith("=="):
            end_para()
            level = len(line) - len(line.lstrip("="))
            add(f"h{min(level, 4)}", line.strip("="))
        elif poem:
            add("v", line.lstrip(":"))
        elif line.startswith(("*", "#", ":", ";")):
            end_para()
            add("li", line.lstrip(_LIST_MARKS))
        elif line.startswith("----"):
            end_para()
        else:
            para.append(line)
    end_para()
    return out
