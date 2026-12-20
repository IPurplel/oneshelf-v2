from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from oneshelf.files import paths
from oneshelf.settings import defaults


def test_arabic_titles_are_kept() -> None:
    assert paths.safe_component("كتاب الأمير الصغير") == "كتاب الأمير الصغير"


@pytest.mark.parametrize(
    "text", ["../x", "a/b", "a\\b", "a\x00b", "..", ".", "", "   ", "\x01\x02", "/etc/passwd"]
)
def test_hostile_text_becomes_one_safe_component(text: str) -> None:
    out = paths.safe_component(text)
    assert out not in ("", ".", "..")
    assert not set(out) & {"/", "\\", "\x00"}
    assert not any(ord(c) < 32 for c in out)
    assert out == out.strip(" .")


def test_long_titles_are_cut_on_a_utf8_boundary() -> None:
    out = paths.safe_component("ب" * 300)  # 2 bytes per letter
    assert len(out.encode()) <= defaults.PATH_COMPONENT_MAX_BYTES
    out.encode()  # still valid UTF-8
    assert out and set(out) == {"ب"}
    assert len(paths.safe_component("x" * 300).encode()) == defaults.PATH_COMPONENT_MAX_BYTES


def test_nfc_normalisation() -> None:
    assert paths.safe_component("e\u0301") == "\u00e9"


def test_target_rel_layout_and_never_escapes_library() -> None:
    rel = paths.target_rel("mangadex", "One/Piece", "abcdef0123456789", "Ch. 12", "0123456789abcdef", "cbz")
    p = PurePosixPath(rel)
    assert p.parts[0] == "library" and p.parts[1] == "mangadex" and len(p.parts) == 4
    assert p.parts[2].endswith("[abcdef01]") and p.parts[3].endswith("[01234567].cbz")
    assert ".." not in p.parts and not p.is_absolute()


def test_target_rel_with_hostile_inputs_stays_inside_library() -> None:
    rel = paths.target_rel("../..", "../../etc", "w" * 20, "/abs\\x", "u" * 20, "../cbz")
    p = PurePosixPath(rel)
    assert p.parts[0] == "library" and len(p.parts) == 4 and ".." not in p.parts
    assert p.suffix == ".cbz"


def test_each_component_fits_a_filename() -> None:
    rel = paths.target_rel("s", "ب" * 400, "w" * 20, "ج" * 400, "u" * 20, "epub")
    assert all(len(part.encode()) <= 255 for part in PurePosixPath(rel).parts)
