"""Search normalisation for OpenITI titles and authors (Arabic and OpenITI's Latin transliteration)."""

from __future__ import annotations

import re
import unicodedata

_TERM = re.compile(r"\w+", re.UNICODE)
_FOLD = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ة": "ه",
        "ى": "ي",
        "ـ": None,  # tatweel
        "ʿ": "c",  # OpenITI writes ayn as "c" (Cabd), so a typed ʿ finds it
        "ʾ": None,
        "’": None,
        "'": None,
        **{chr(0x660 + i): str(i) for i in range(10)},
        **{chr(0x6F0 + i): str(i) for i in range(10)},
    }
)
_AL = "ال"


def terms(text: str) -> list[str]:
    """Normalised search terms: NFKD with combining marks (harakat, Latin diacritics) dropped, alef forms,
    ta marbuta/ha and alef maqsura/ya folded, tatweel removed, lower-cased, a leading definite article of an
    Arabic word (>= 5 letters, so the name of God stays whole) removed."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    out: list[str] = []
    for t in _TERM.findall(stripped.translate(_FOLD).lower()):
        if t.startswith(_AL) and len(t) >= 5:
            t = t[len(_AL) :]
        out.append(t)
    return out


def norm(text: str) -> str:
    return " ".join(terms(text))
