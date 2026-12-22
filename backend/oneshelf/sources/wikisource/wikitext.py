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

_POEM_ON, _POEM_OFF, _VERSE = "\x01", "\x02", "\x03"
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9]*)(?=[\s/>])([^<>]*)>")
_DROP_WITH_CONTENT = frozenset(
    {"ref", "script", "style", "math", "gallery", "includeonly", "timeline", "templatestyles", "score"}
)
_EXT_LINK = re.compile(r"\[(?:https?:)?//[^\s\[\]]*[ \t]*([^\[\]\n]*)\]")
_QUOTES = re.compile(r"'{2,}")
_MAGIC = re.compile(r"__[A-Z]+__")
_SPACE = re.compile(r"[ \t\u00a0]+")
_MAX_DEPTH = 40
_HEMISTICH = "\u2003\u2003"
_HIDDEN_NS = frozenset({"ملف", "صورة", "تصنيف", "file", "image", "category"})
_AUTHOR_PARAMS = frozenset({"مؤلف", "المؤلف", "author"})
# Verse templates, by name without spaces or underscores (ledger section 8). ``بيت``: one verse, its arguments the
# hemistichs. ``أبيات``: one verse per line, the hemistichs split by ``\\``. ``قصيدة1``: one hemistich per argument.
_ONE_VERSE = frozenset({"بيت", "بيتشعر"})
_VERSE_ROWS = "أبيات"
_VERSE_PAIRS = "قصيدة1"
_VERSE_TEMPLATES = _ONE_VERSE | {_VERSE_ROWS, _VERSE_PAIRS}
_NAME_GAP = re.compile(r"[\s_]+")
_NAME_MAX_CHARS = 64  # how much of an enclosing template is looked at for its name
_KEEP_TEMPLATES = frozenset({"مركز", "وسط", "توسيط", "center"})
_DISAMBIG = frozenset({"توضيح", "صفحة توضيح", "disambig"})


@dataclass(frozen=True)
class Parsed:
    blocks: list[tuple[str, str]]
    author: str | None
    links: list[str]  # link targets in order (used to order sub-pages)
    disambiguation: bool


def _strip_tags(text: str) -> str:
    out: list[str] = []
    pos, skipping = 0, ""
    for m in _TAG.finditer(text):
        if not skipping:
            out.append(text[pos : m.start()])
        pos = m.end()
        closing, name, rest = m.group(1), m.group(2).lower(), m.group(3)
        if skipping:
            if closing and name == skipping:
                skipping = ""
        elif name in _DROP_WITH_CONTENT:
            if not closing and not rest.rstrip().endswith("/"):
                skipping = name
        elif name == "br":
            out.append("\n")
        elif name == "poem":
            out.append(f"\n{_POEM_OFF if closing else _POEM_ON}\n")
    if not skipping:
        out.append(text[pos:])
    return "".join(out)


def _template_name(body: str) -> str:
    name = _NAME_GAP.sub("", body.split("|", 1)[0]).lower()
    # Sub-templates such as ``أبيات/ملعب`` (Imru' al-Qais's mu'allaqa) take the same rows as ``أبيات``.
    return _VERSE_ROWS if name.startswith(_VERSE_ROWS + "/") else name


def _verses(name: str, args: list[str]) -> list[list[str]]:
    """The hemistichs of each verse of a verse template, from its positional arguments."""
    if name == _VERSE_ROWS:
        return [row.split("\\\\") for arg in args for row in arg.split("\n")]
    if name == _VERSE_PAIRS:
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


def parse(wikitext: str) -> Parsed:
    author: list[str] = []
    links: list[str] = []
    disambiguation: list[bool] = []

    def link(body: str, outer: list[str]) -> str:
        parts = body.split("|")
        target = parts[0].strip()
        if ":" in target and target.split(":", 1)[0].strip().lower() in _HIDDEN_NS:
            return ""
        links.append(target)
        label = parts[-1].strip() if len(parts) > 1 else ""
        return label or target.lstrip("/:").rstrip("/")

    def template(body: str, outer: list[str]) -> str:
        parts = body.split("|")
        name = _template_name(body)
        positional: list[str] = []
        for part in parts[1:]:
            key, eq, value = part.partition("=")
            # a poem's text may hold "=": what spans lines or hemistichs is not a parameter name
            if not eq or (name in _VERSE_TEMPLATES and ("\n" in key.strip() or "\\\\" in key)):
                positional.append(part.strip())
            elif key.strip().lower() in _AUTHOR_PARAMS and value.strip():
                author.append(value.strip())
        if name in _DISAMBIG:
            disambiguation.append(True)
        if name in _VERSE_TEMPLATES:
            out: list[str] = []
            for verse in _verses(name, positional):
                line = _HEMISTICH.join(h for h in (p.strip() for p in verse) if h)
                if line:
                    out.append(f"\n{_VERSE}{line}")
            return "".join(out) + "\n"
        in_verse = any(_template_name(o[:_NAME_MAX_CHARS]) in _VERSE_TEMPLATES for o in outer)
        if positional and (name in _KEEP_TEMPLATES or in_verse):
            return positional[-1]
        return ""

    text = _CTRL.sub("", wikitext.replace("\r\n", "\n"))
    text = _strip_tags(_COMMENT.sub("", text))
    text = _nested(text, "[[", "]]", link)
    text = _nested(text, "{{", "}}", template)
    text = _EXT_LINK.sub(lambda m: m.group(1), text)
    text = _MAGIC.sub("", _QUOTES.sub("", text))
    name = _clean(author[0]) if author else ""
    return Parsed(_blocks(text), name or None, links, bool(disambiguation))


def to_blocks(wikitext: str) -> list[tuple[str, str]]:
    return parse(wikitext).blocks


def _clean(s: str) -> str:
    return _SPACE.sub(" ", _CTRL.sub("", html.unescape(s))).strip(" ")


def _blocks(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    para: list[str] = []
    poem = False
    table = 0

    def add(kind: str, s: str) -> None:
        s = _clean(s)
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
        elif line.startswith("{|"):
            end_para()
            table += 1
        elif table and line.startswith("|}"):
            end_para()
            table -= 1
        elif table and line.startswith("|-"):
            end_para()
        elif table and line.startswith(("|", "!")):
            end_para()
            for cell in line.lstrip("|!+").split("||"):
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
            add("li", line.lstrip("*#:; "))
        elif line.startswith("----"):
            end_para()
        else:
            para.append(line)
    end_para()
    return out
