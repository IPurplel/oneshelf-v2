"""Local import: the upload validator and the ``ImportWorker`` thread (STUB: P3-4; plan 6 P3-4).

Contract for the app wiring: ``ImportWorker(config, store, local_index, local_titles, caches, renderer)``;
``start()`` / ``stop()``; ``kick()`` wakes the worker after E54 queued a job.
"""

from __future__ import annotations

from oneshelf.config import Config
from oneshelf.core.caches import Caches
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.types import ContentStore
from oneshelf.reader.pdf_types import PdfRenderer
from oneshelf.sources.local import LocalTitles


class ImportWorker:
    def __init__(
        self,
        config: Config,
        store: ContentStore,
        local_index: LocalIndex,
        local_titles: LocalTitles,
        caches: Caches,
        renderer: PdfRenderer,
    ) -> None:
        raise NotImplementedError("P3-4")

    def start(self) -> None:
        raise NotImplementedError("P3-4")

    def stop(self) -> None:
        raise NotImplementedError("P3-4")

    def kick(self) -> None:
        raise NotImplementedError("P3-4")
