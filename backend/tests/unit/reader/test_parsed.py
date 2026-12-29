from __future__ import annotations

import json
from typing import Any

import pytest

from oneshelf.reader.parsed import ParsedEntries
from oneshelf.settings import defaults
from tests.unit.reader.conftest import Rig


def entries(rig: Rig) -> tuple[ParsedEntries[Any], list[int]]:
    parsed: list[int] = []

    def parse(raw: Any) -> Any:
        parsed.append(1)
        return dict(raw)

    return ParsedEntries(rig.caches.book_html, parse), parsed


def test_an_entry_is_parsed_once(rig: Rig) -> None:
    got, parsed = entries(rig)
    assert got.get("k") is None
    rig.caches.book_html.put_json("k", {"a": 1})
    assert got.get("k") == {"a": 1} and got.get("k") is got.get("k")
    assert len(parsed) == 1


def test_a_replaced_or_evicted_entry_is_never_answered_from_the_parsed_copy(rig: Rig) -> None:
    got, _ = entries(rig)
    rig.caches.book_html.put_json("k", {"a": 1})
    got.get("k")
    rig.caches.book_html.put_json("k", {"a": 2})
    assert got.get("k") == {"a": 2}
    rig.caches.book_html.evict("k")
    assert got.get("k") is None and not got._kept  # noqa: SLF001


def test_a_copy_read_from_the_disk_again_is_not_parsed_again(rig: Rig) -> None:
    got, parsed = entries(rig)
    rig.caches.book_html.put_json("k", {"a": 1})
    got.get("k")
    rig.caches.mem.discard("book_html", "k")
    assert got.get("k") == {"a": 1} and len(parsed) == 1


def test_what_is_kept_is_bounded(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    got, parsed = entries(rig)
    for i in range(defaults.PARSED_ENTRIES + 5):
        rig.caches.book_html.put_json(f"k{i}", {"a": i})
        got.get(f"k{i}")
    assert len(got._kept) == defaults.PARSED_ENTRIES  # noqa: SLF001
    big = {"a": "x"}
    monkeypatch.setattr(defaults, "PARSED_ENTRY_MAX_BYTES", len(json.dumps(big)) - 1)
    rig.caches.book_html.put_json("big", big)
    parsed.clear()
    assert got.get("big") == got.get("big") == big and len(parsed) == 2


@pytest.mark.parametrize("raw", [b"[1, 2]", b"{broken"])
def test_something_else_under_the_key_is_no_entry(rig: Rig, raw: bytes) -> None:
    got, _ = entries(rig)
    rig.caches.book_html.put_bytes("k", raw, "application/json")
    assert got.get("k") is None
