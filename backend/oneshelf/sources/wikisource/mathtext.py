"""TeX (the body of ``<math>``) -> one line of plain text, for a reader that shows text only: ``\\frac{a}{b}`` ->
``a/b``, ``x^2`` -> ``x²``. Nothing is executed or expanded, an unknown command is shown by its name, and one pass
over the tokens does it all, so odd markup cannot make it slow."""

from __future__ import annotations

import re
import unicodedata

_TOKEN = re.compile(r"\\[A-Za-z]+\*?|\\.|\s+|.", re.DOTALL)
_BEGIN = re.compile(r"\\(?:begin|end)\s*\{([A-Za-z]*)\*?\}(?:\s*\{[lcr|\s]*\})?")
_ALIGNED = frozenset({"align", "aligned", "alignat", "eqnarray", "split", "gather", "gathered"})
_SPACE = re.compile(r"\s+")
_LOOSE = re.compile(r"\s+(?=[,;)])|(?<=\()\s+")
_MAX_DEPTH = 30


def _names(text: str) -> list[str]:
    return text.split()


_SYMBOLS = {
    **{
        name: chr(code)
        for code, name in enumerate(
            _names(
                "alpha beta gamma delta varepsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho varsigma "
                "sigma tau upsilon varphi chi psi omega"
            ),
            0x3B1,
        )
    },
    **{"epsilon": "ϵ", "vartheta": "ϑ", "phi": "ϕ", "varrho": "ϱ", "varpi": "ϖ"},
    **{"Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ"},
    **{"Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω", "hbar": "ℏ", "ell": "ℓ", "Re": "ℜ", "Im": "ℑ"},
    **{"times": "×", "div": "÷", "cdot": "·", "ast": "∗", "star": "⋆", "circ": "∘", "bullet": "•", "pm": "±"},
    **{
        "mp": "∓",
        "oplus": "⊕",
        "otimes": "⊗",
        "odot": "⊙",
        "wedge": "∧",
        "land": "∧",
        "vee": "∨",
        "lor": "∨",
    },
    **{"leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠", "ll": "≪", "gg": "≫", "lt": "<"},
    **{"gt": ">", "leqslant": "≤", "geqslant": "≥", "equiv": "≡", "approx": "≈", "sim": "∼", "simeq": "≃"},
    **{"cong": "≅", "propto": "∝", "perp": "⊥", "parallel": "∥", "mid": "|", "vert": "|", "Vert": "‖"},
    **{"in": "∈", "notin": "∉", "ni": "∋", "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇"},
    **{"cup": "∪", "cap": "∩", "setminus": "∖", "backslash": "\\", "emptyset": "∅", "varnothing": "∅"},
    **{"forall": "∀", "exists": "∃", "nexists": "∄", "neg": "¬", "lnot": "¬", "infty": "∞", "partial": "∂"},
    **{"nabla": "∇", "sum": "∑", "prod": "∏", "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮"},
    **{"to": "→", "rightarrow": "→", "longrightarrow": "⟶", "leftarrow": "←", "gets": "←", "mapsto": "↦"},
    **{"leftrightarrow": "↔", "Rightarrow": "⇒", "implies": "⟹", "Longrightarrow": "⟹", "Leftarrow": "⇐"},
    **{
        "Leftrightarrow": "⇔",
        "iff": "⟺",
        "Longleftrightarrow": "⟺",
        "rightleftharpoons": "⇌",
        "uparrow": "↑",
    },
    **{"downarrow": "↓", "ldots": "…", "dots": "…", "cdots": "⋯", "vdots": "⋮", "ddots": "⋱", "dotsc": "…"},
    **{"langle": "⟨", "rangle": "⟩", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "lbrace": "{"},
    **{"rbrace": "}", "lbrack": "[", "rbrack": "]", "lvert": "|", "rvert": "|", "lVert": "‖", "rVert": "‖"},
    **{"prime": "′", "angle": "∠", "triangle": "△", "therefore": "∴", "because": "∵", "square": "□"},
    **{
        "degree": "°",
        "aleph": "ℵ",
        "top": "⊤",
        "bot": "⊥",
        "vdash": "⊢",
        "models": "⊨",
        "quad": " ",
        "qquad": " ",
    },
    **{
        "R": "ℝ",
        "infin": "∞",
        "empty": "∅",
        "bigcup": "⋃",
        "bigcap": "⋂",
        "smallsetminus": "∖",
        "colon": ":",
    },
    **{"dagger": "†", "varkappa": "ϰ", "backprime": "‵", "Box": "□", "diamond": "⋄", "longmapsto": "⟼"},
}
# say nothing: size and style switches
_SILENT = frozenset(
    _names(
        "left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr displaystyle textstyle "
        "scriptstyle scriptscriptstyle limits nolimits nonumber hline rm bf it sf tt cal boldmath"
    )
)
_DROP_ARGUMENT = frozenset(_names("color label tag hspace vspace phantom vphantom hphantom"))
_PLAIN = frozenset(
    _names(
        "text textrm textbf textit textsf texttt mbox hbox mathrm mathbf mathit mathsf mathtt mathcal mathfrak "
        "mathscr boldsymbol bm pmb operatorname underbrace overbrace underline boxed cancel ce rm"
    )
)
_LINE, _ARROW = "\u0305", "\u20d7"  # over everything they are put on, not only over one letter
_ACCENTS = {
    **{"bar": _LINE, "overline": _LINE, "hat": "\u0302", "widehat": "\u0302", "tilde": "\u0303"},
    **{"widetilde": "\u0303", "vec": _ARROW, "overrightarrow": _ARROW, "dot": "\u0307", "ddot": "\u0308"},
}
_DOUBLE = dict(zip("NZQRCPEH", "ℕℤℚℝℂℙ𝔼ℍ", strict=True))
_SUPER = dict(zip("0123456789+-=()ni", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ", strict=True))
_SUB = dict(zip("0123456789+-=()aeoxijknmprstuv", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓᵢⱼₖₙₘₚᵣₛₜᵤᵥ", strict=True))


def _group(s: str) -> str:
    """``s`` in brackets, unless it reads as one thing without them."""
    return s if len(s) < 2 or s.isalnum() else f"({s})"


def _accented(s: str, mark: str) -> str:
    """``AB`` with a line over both letters, or with an arrow after the last one; a hat or a dot needs one letter."""
    if mark == _LINE:
        return "".join(c if c.isspace() or unicodedata.combining(c) else c + mark for c in s)
    return s + mark if len(s) == 1 or (mark == _ARROW and s.isalnum()) else s


def _script(s: str, mark: str, small: dict[str, str]) -> str:
    s = s.strip()
    if s in ("∘", "°") and mark == "^":
        return "°"
    if s and not s.strip("′∗*"):
        return s
    if s and all(c in small for c in s):
        return "".join(small[c] for c in s)
    return mark + _group(s) if s else ""


class _Reader:
    def __init__(self, tex: str) -> None:
        self._tokens = _TOKEN.findall(tex)
        self._at = 0

    def _next(self) -> str | None:
        if self._at >= len(self._tokens):
            return None
        self._at += 1
        return str(self._tokens[self._at - 1])

    def _peek(self) -> str:
        return str(self._tokens[self._at]) if self._at < len(self._tokens) else ""

    def run(self, depth: int = 0, *, until: str = "") -> str:
        out: list[str] = []
        above: list[str] = []  # ``{a \over b}``
        while (tok := self._next()) is not None:
            if tok == until:
                break
            if tok == "\\over":
                above.append(_group("".join(out).strip()))
                out = []
            elif tok != "}":  # an unmatched brace says nothing
                out.append(self._item(tok, depth))
        text = "".join(out)
        return "/".join([*above, _group(text.strip())]) if above else text

    def _argument(self, depth: int, *, strip: bool = True) -> str:
        while self._peek().isspace():
            self._at += 1
        tok = self._next()
        said = "" if tok is None or tok == "}" else self._item(tok, depth)
        return said.strip() if strip else said

    def _item(self, tok: str, depth: int) -> str:
        if depth >= _MAX_DEPTH:
            return "" if tok in "{}" else tok
        if tok == "{":
            return self.run(depth + 1, until="}")
        if tok in "^_":
            said = _script(self._argument(depth + 1), tok, _SUPER if tok == "^" else _SUB)
            after = self._peek()[:1]  # "^∞ a": what follows is not part of the exponent
            return (
                said + " "
                if said[:1] == tok and said[-1] != ")" and (after.isalnum() or after == "\\")
                else said
            )
        if tok == "'":
            return "′"
        if tok in "&~":
            return " "
        if tok[0] != "\\" or len(tok) == 1:
            return tok
        return self._command(tok[1:].rstrip("*") or "*", depth)

    def _command(self, name: str, depth: int) -> str:
        if not name[0].isalpha():
            return {"\\": "; ", "|": "‖", "!": ""}.get(name, name if name in "{}%$#&_" else " ")
        if name in _SYMBOLS:
            return _SYMBOLS[name]
        if name in _SILENT:
            if name in ("left", "right", "middle") and self._peek() == ".":
                self._at += 1
            return ""
        if name in _DROP_ARGUMENT:
            self._argument(depth + 1)
            return ""
        if name in _PLAIN:
            return self._argument(depth + 1, strip=False)  # "5\text{ m}"
        if name == "not":
            arg = self._argument(depth + 1)
            return f"{arg[:1]}\u0338{arg[1:]}"
        if name == "pmod":
            return f" (mod {self._argument(depth + 1)})"
        if name in ("mathbb", "Bbb"):
            arg = self._argument(depth + 1)
            return "".join(_DOUBLE.get(c, c) for c in arg)
        if name in _ACCENTS:
            arg = self._argument(depth + 1)
            return _accented(arg, _ACCENTS[name])
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            top, bottom = self._argument(depth + 1), self._argument(depth + 1)
            return f"{_group(top)}/{_group(bottom)}"
        if name in ("binom", "dbinom", "tbinom"):
            top, bottom = self._argument(depth + 1), self._argument(depth + 1)
            return f"C({top}, {bottom})"
        if name in ("stackrel", "overset", "underset"):
            self._argument(depth + 1)
            return self._argument(depth + 1)
        if name == "sqrt":
            root = ""
            if self._peek() == "[":
                self._at += 1
                root = _script(self.run(depth + 1, until="]"), "^", _SUPER)
            return f"{root}√{_group(self._argument(depth + 1))}"
        after = self._peek()  # ``\sin\theta``: a name (sin, log, lim) stands apart from what follows it
        return name if not after or after[0] in "{}^_(), " or after.isspace() else name + " "


def to_text(tex: str) -> str:
    cells: list[bool] = []

    def environment(m: re.Match[str]) -> str:
        cells.append(m[1] not in _ALIGNED and m[1] != "")
        return " "

    tex = _BEGIN.sub(environment, tex)
    if any(cells):  # a matrix or a list of cases: its columns stay apart
        tex = re.sub(r"(?<!\\)&", ", ", tex)
    text = _SPACE.sub(" ", _Reader(tex).run()).strip().removesuffix(";")
    return _LOOSE.sub("", text).strip()
