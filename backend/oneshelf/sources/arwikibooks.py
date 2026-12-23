"""ويكي الكتب · Arabic Wikibooks. مساهمو ويكي الكتب — CC BY-SA 4.0.

The shared wiki adapter (``sources/wikisource/``) read from the ``arwikibooks`` content export.
"""

from __future__ import annotations

from oneshelf.sources.wikisource import WikisourceAdapter
from oneshelf.sources.wikisource.project import ARWIKIBOOKS


class ArWikibooksAdapter(WikisourceAdapter):
    project = ARWIKIBOOKS
