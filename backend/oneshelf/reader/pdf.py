"""PoolPdfRenderer (stub; owned by P3b). Satisfies the ``PdfRenderer`` protocol so the app can be wired now."""

from __future__ import annotations

from pathlib import Path

from oneshelf.reader.pdf_types import PdfInfo
from oneshelf.settings import defaults
from oneshelf.sources.base import Priority


class PoolPdfRenderer:
    def __init__(self, *, workers: int = defaults.PDF_RENDER_WORKERS) -> None:
        self.workers = workers

    def info(self, path: Path) -> PdfInfo:
        raise NotImplementedError("owned by P3b")

    def render(self, path: Path, index: int, *, width_px: int, priority: Priority) -> bytes:
        raise NotImplementedError("owned by P3b")

    def close(self) -> None:
        return None
