"""ويكي الاقتباس · Arabic Wikiquote. مساهمو ويكي الاقتباس — CC BY-SA 4.0.

The shared wiki adapter (``sources/wikisource/``) read from the ``arwikiquote`` content export.
"""

from __future__ import annotations

from oneshelf.sources.wikisource import WikisourceAdapter
from oneshelf.sources.wikisource.project import ARWIKIQUOTE


class ArWikiquoteAdapter(WikisourceAdapter):
    project = ARWIKIQUOTE
