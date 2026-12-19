"""May this profile download this unit? (STUB: P3-2; plan 0.1 and P3-2 item 1).

``check(conn, registry, local_index, settings, profile_id | None, unit_id)``: the requester's content filter and
hidden sources, ``classify_unit`` in {pages, epub}, ``source_download_allowed``, never WEBTOON/Tapas.
"""

from __future__ import annotations

from typing import Any, Literal

from oneshelf.files.household_repo import FilesSettings
from oneshelf.files.local_index import LocalIndex
from oneshelf.sources.base import SourceRegistry

Eligibility = Literal["ok", "already_local", "queued", "not_readable", "source_policy"]


def check(
    conn: Any,
    registry: SourceRegistry,
    local_index: LocalIndex,
    settings: FilesSettings,
    profile_id: str | None,
    unit_id: str,
) -> Eligibility:
    raise NotImplementedError("P3-2")
