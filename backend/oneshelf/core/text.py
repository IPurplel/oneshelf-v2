from __future__ import annotations

import re
import unicodedata

_TASHKEEL = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_TATWEEL = "\u0640"
_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789",
)
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي"})
_WS = re.compile(r"\s+")


def normalize_key(text: str) -> str:
    """Search/identity key: NFKC, casefold, Arabic folding, ASCII digits, collapsed whitespace. Never display."""
    s = unicodedata.normalize("NFKC", text).casefold()
    s = _TASHKEEL.sub("", s).replace(_TATWEEL, "")
    s = s.translate(_LETTERS).translate(_DIGITS)
    return _WS.sub(" ", s).strip()
