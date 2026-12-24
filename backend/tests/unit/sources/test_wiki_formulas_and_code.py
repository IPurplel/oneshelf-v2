"""Lessons on Wikiversity and Wikibooks hold formulas, code, boxes and tables: none of it may leave a hole in the
text or show its markup."""

from __future__ import annotations

import time

import pytest

from oneshelf.sources.wikisource import wikitext
from oneshelf.sources.wikisource.epub import _sections
from oneshelf.sources.wikisource.mathtext import to_text
from oneshelf.sources.wikisource.project import ARWIKIVERSITY, ENWIKIVERSITY

AR, EN = ARWIKIVERSITY.dialect, ENWIKIVERSITY.dialect


def _plain(text: str, dialect: wikitext.Dialect = EN) -> list[tuple[str, str]]:
    return [
        (k, t.replace("\u2066", "").replace("\u2069", "")) for k, t in wikitext.to_blocks(text, dialect) if t
    ]


@pytest.mark.parametrize(
    ("tex", "shown"),
    [
        (r"F'(x)=f(x)", "F′(x)=f(x)"),
        (r"x_0^2 + y^{n+1}", "x₀² + yⁿ⁺¹"),
        (r"\frac{a+b}{2}", "(a+b)/2"),
        (r"{a \over b+1}", "a/(b+1)"),
        (r"\sqrt[3]{x+1}", "³√(x+1)"),
        (r"\forall x \in \mathbb{R}", "∀ x ∈ ℝ"),
        (r"\left( \sin\theta \right)", "(sin θ)"),
        (r"6.9\text{ m}", "6.9 m"),
        (r"90^\circ", "90°"),
        (r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}", "a, b; c, d"),
        (r"\begin{align} x &= 1 \\ y &= 2 \end{align}", "x = 1; y = 2"),
        (r"\vec{F}=m\vec a", "F\u20d7=ma\u20d7"),
        (r"\overrightarrow{OM}", "OM\u20d7"),
        (r"\overline{AB}", "A\u0305B\u0305"),
        (r"\overline{z_1+z_2}", "z\u0305₁\u0305+\u0305z\u0305₂\u0305"),
        (r"\overline{\vec{a}b}", "a\u0305\u20d7b\u0305"),
        (r"\mathbb{C}^* \ni z_A", "ℂ* ∋ z_A"),
        (r"\sum_{n=0}^\infty a_n", "∑ₙ₌₀^∞ aₙ"),
        (r"z_Ax", "z_A x"),
        (r"\unknowncmd{x}", "unknowncmdx"),
        (r"a}}{b", "ab"),
        (r"\frac", "/"),
        ("", ""),
    ],
)
def test_a_formula_reads_as_text(tex: str, shown: str) -> None:
    assert to_text(tex) == shown


@pytest.mark.parametrize(
    "tex", ["{" * 60_000, "^" * 60_000, r"\frac" * 20_000, r"\over" * 20_000, "\\" * 60_001]
)
def test_odd_tex_is_neither_slow_nor_fatal(tex: str) -> None:
    start = time.perf_counter()
    to_text(tex)
    assert time.perf_counter() - start < 2


def test_a_formula_stays_in_its_sentence_left_to_right() -> None:
    source = "لتكن <math>f''(x)=|x|</math> دالة"
    assert wikitext.to_blocks(source, AR) == [("p", "لتكن \u2066f′′(x)=|x|\u2069 دالة")]


def test_a_formula_survives_tables_and_templates() -> None:
    assert _plain("{|\n| <math>|a|</math> || b\n|}") == [("p", "|a|"), ("p", "b")]
    assert _plain("{{NUMBLK|:|<math>a=b|c</math>|1}}") == [("p", "a=b|c")]
    assert _plain("{{تعريف|محتوى=لتكن <math>a=1</math>|عنوان=تعريف}}", AR) == [("p", "لتكن a=1")]


def test_a_box_without_a_formula_shows_its_text() -> None:
    assert _plain("{{خاصية|محتوى=تنتشر الموجة.|عرض=70%}}", AR) == [("p", "تنتشر الموجة.")]
    assert _plain("* {{وإو|طب/الظهر|Anatomy|نص=الظهر}}", AR) == [("li", "الظهر")]
    assert _plain("see {{math|1=''x'' = 2}} and {{w|Vector space|spaces}}") == [("p", "see x = 2 and spaces")]


def test_code_keeps_its_lines() -> None:
    source = 'Try:\n<syntaxhighlight lang="c">\n#include <stdio.h>\nint main() {\n  a[[0]] = "{{x}}";\n}\n</syntaxhighlight>\nDone'
    assert _plain(source) == [
        ("p", "Try:"),
        ("v", "#include <stdio.h>"),
        ("v", "int main() {"),
        ("v", '\u00a0\u00a0a[[0]] = "{{x}}";'),
        ("v", "}"),
        ("p", "Done"),
    ]
    assert _plain('use <syntaxhighlight lang="py" inline>x = 1</syntaxhighlight> here') == [
        ("p", "use x = 1 here")
    ]
    assert _plain("<pre>a &lt; b</pre>") == [("v", "a < b")]


def test_arabic_page_switches_are_not_text() -> None:
    assert _plain("__لافهرس__\n__فهرس__\n__NOTOC__", AR) == []
    assert _plain("the __init__ method") == [("p", "the __init__ method")]


def test_header_cells_and_indented_tables() -> None:
    assert _plain("{|\n! الحيوان !! الأنثى\n|}", AR) == [("p", "الحيوان"), ("p", "الأنثى")]
    assert _plain('::{| class="x"\n| a || wow!! b\n|}') == [("p", "a"), ("p", "wow!! b")]


def test_a_page_cannot_forge_a_placeholder() -> None:
    assert _plain("<math>a</math> &#4;0&#5; \x040\x05") == [("p", "a 0 0")]


def test_a_heading_the_page_repeats_shows_once() -> None:
    lesson = [("h2", "Operations"), ("h3", "Operations"), ("p", "Text."), ("h3", "Operations")]
    files, nav = _sections("Numbers", [[("h2", "Numbers"), ("p", "Intro.")], lesson])
    assert files[0] == "<h1>Numbers</h1><p>Intro.</p>"
    assert files[1].count("Operations") == 2  # the one after the text is the author's own
    assert [t for _, t in nav] == ["Numbers", "Operations", "Operations"]
