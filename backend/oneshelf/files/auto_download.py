"""Auto-download while reading (O-20, INV-8: off by default).

``notify_progress`` is called by ``progress.service.write`` after the progress transaction committed. It never
blocks and never raises: it hands (profile, unit) to the registered hook (the download engine's ``on_progress``,
which only enqueues work for its own thread). With no hook registered it does nothing. P3-2 implements the engine
side; the wiring (``set_hook``) is already in ``app.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

log = logging.getLogger("oneshelf.files.auto_download")

_hook: Callable[[str, str], None] | None = None


def set_hook(hook: Callable[[str, str], None] | None) -> None:
    global _hook
    _hook = hook


def notify_progress(profile_id: str, unit_id: str) -> None:
    hook = _hook
    if hook is None:
        return
    try:
        hook(profile_id, unit_id)
    except Exception:  # noqa: BLE001  (a progress write must never fail because of a download hint)
        log.warning("auto-download hook failed", exc_info=True)
