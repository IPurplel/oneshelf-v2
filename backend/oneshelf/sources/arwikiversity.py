"""ويكي الجامعة · Arabic Wikiversity. مساهمو ويكي الجامعة — CC BY-SA 4.0.

The shared wiki adapter (``sources/wikisource/``) read from the ``arwikiversity`` content export.
"""

from __future__ import annotations

from oneshelf.sources.wikisource import WikisourceAdapter
from oneshelf.sources.wikisource.project import ARWIKIVERSITY


class ArWikiversityAdapter(WikisourceAdapter):
    project = ARWIKIVERSITY
