"""Safe file names for the content disk (CONTRACT FILE; plan 4.3). Titles come from untrusted sources."""

from __future__ import annotations

import re
import unicodedata

from oneshelf.settings import defaults

_DROP = re.compile(r"[/\\\x00]")
_EXT = re.compile(r"[^a-z0-9]")


def safe_component(text: str, max_bytes: int = defaults.PATH_COMPONENT_MAX_BYTES) -> str:
    """One path component from arbitrary text: NFC, no ``/ \\ NUL`` or control characters, no leading or trailing
    dots or spaces, at most ``max_bytes`` of UTF-8 (cut on a character boundary), never empty, never ``.``/``..``."""
    out = unicodedata.normalize("NFC", text)
    out = _DROP.sub("", out)
    out = "".join(c for c in out if unicodedata.category(c) != "Cc")
    out = out.strip(" .")
    out = out.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore").strip(" .")
    return out or "_"


def target_rel(source_id: str, work_title: str, work_id: str, unit_label: str, unit_id: str, ext: str) -> str:
    """``library/{source}/{work} [{work_id[:8]}]/{unit} [{unit_id[:8]}].{ext}`` relative to the content root.

    The id suffixes keep two works (or units) with the same title apart; every component is sanitised, so the
    result can never leave ``library/``."""
    suffix = _EXT.sub("", ext.lower()) or "bin"
    work = f"{safe_component(work_title, defaults.PATH_COMPONENT_MAX_BYTES)} [{safe_component(work_id[:8])}]"
    unit = f"{safe_component(unit_label, defaults.PATH_COMPONENT_MAX_BYTES)} [{safe_component(unit_id[:8])}].{suffix}"
    return f"{defaults.CONTENT_LIBRARY_DIR}/{safe_component(source_id)}/{work}/{unit}"
