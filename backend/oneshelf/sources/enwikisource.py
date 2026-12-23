"""Wikisource (English). Wikisource contributors — CC BY-SA 4.0.

The shared wiki adapter (``sources/wikisource/``) read from the ``enwikisource`` content export.
"""

from __future__ import annotations

from oneshelf.sources.wikisource import WikisourceAdapter
from oneshelf.sources.wikisource.project import ENWIKISOURCE


class EnWikisourceAdapter(WikisourceAdapter):
    project = ENWIKISOURCE
