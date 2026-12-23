"""The wikis the adapter can read: one description per source id. All share the export family
``dumps.wikimedia.org/other/mediawiki_content_current/<db>/``.

Hosts, classes, export URL and limits are in ``settings.defaults`` under the project's ``prefix``; a limit a
project does not set itself is Arabic Wikisource's (``WIKISOURCE_*``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from oneshelf.settings import defaults
from oneshelf.sources.wikisource import wikitext


@dataclass(frozen=True)
class WikiProject:
    source_id: str  # also names the index file and the download directory
    db: str  # the export's database name
    prefix: str
    name: str
    label: str  # in error messages
    language: str
    direction: Literal["rtl", "ltr"]
    site: str  # only for links shown to the reader; never requested
    attribution: str
    credit: str  # the EPUB's closing line, before the licence
    truncated: str  # said at the end of a shortened book
    wiki_name: str  # in the EPUB's rights line
    dialect: wikitext.Dialect
    skip_prefixes: tuple[str, ...] = ()  # main-namespace titles that are not works
    skip_suffixes: tuple[str, ...] = ()  # sub-pages that repeat the book
    work_namespaces: tuple[str, ...] = ("0",)
    scan_names: tuple[str, ...] = ()  # names of the ProofreadPage "Page" namespace; () = the wiki has none
    scan_ns: str = ""  # its number when <siteinfo> does not name it
    roman_order: bool = False  # sibling sub-pages numbered "Chapter IV" sort by value

    def limit(self, name: str) -> int:
        own = f"{self.prefix}_{name}"
        return int(getattr(defaults, own if hasattr(defaults, own) else f"WIKISOURCE_{name}"))

    def index_max_bytes(self) -> int | None:
        value = getattr(defaults, f"{self.prefix}_INDEX_MAX_BYTES", None)
        return None if value is None else int(value)

    @property
    def export_url(self) -> str:
        return str(getattr(defaults, f"{self.prefix}_EXPORT_URL"))


ARWIKISOURCE = WikiProject(
    source_id="wikisource",
    db="arwikisource",
    prefix="WIKISOURCE",
    name="ويكي مصدر · Arabic Wikisource",
    label="Wikisource",
    language="ar",
    direction="rtl",
    site="ar.wikisource.org",
    attribution="Arabic Wikisource contributors — CC BY-SA 4.0",
    credit="المصدر: ويكي مصدر",
    truncated="تتمة النص على ويكي مصدر: ",
    wiki_name="Arabic Wikisource",
    dialect=wikitext.ARABIC,
    skip_prefixes=("مؤلف:", "بوابة:", "فهرس:"),
    scan_names=("صفحة", "Page"),
    scan_ns="104",
)
ENWIKISOURCE = WikiProject(
    source_id="enwikisource",
    db="enwikisource",
    prefix="ENWIKISOURCE",
    name="Wikisource (English)",
    label="Wikisource",
    language="en",
    direction="ltr",
    site="en.wikisource.org",
    attribution="Wikisource contributors — CC BY-SA 4.0",
    credit="Source: Wikisource",
    truncated="The rest of the text is on Wikisource: ",
    wiki_name="Wikisource",
    dialect=wikitext.ENGLISH,
    skip_prefixes=("Author:", "Portal:", "Index:"),
    scan_names=("Page",),
    scan_ns="104",
    roman_order=True,
)
ARWIKIBOOKS = WikiProject(
    source_id="arwikibooks",
    db="arwikibooks",
    prefix="ARWIKIBOOKS",
    name="ويكي الكتب · Arabic Wikibooks",
    label="Wikibooks",
    language="ar",
    direction="rtl",
    site="ar.wikibooks.org",
    attribution="مساهمو ويكي الكتب — CC BY-SA 4.0",
    credit="المصدر: ويكي الكتب",
    truncated="تتمة النص على ويكي الكتب: ",
    wiki_name="Arabic Wikibooks",
    dialect=wikitext.ARABIC,
    skip_suffixes=("/نسخة للطباعة", "/طباعة"),
)
ENWIKIBOOKS = WikiProject(
    source_id="enwikibooks",
    db="enwikibooks",
    prefix="ENWIKIBOOKS",
    name="Wikibooks (English)",
    label="Wikibooks",
    language="en",
    direction="ltr",
    site="en.wikibooks.org",
    attribution="Wikibooks contributors — CC BY-SA 4.0",
    credit="Source: Wikibooks",
    truncated="The rest of the text is on Wikibooks: ",
    wiki_name="Wikibooks",
    dialect=wikitext.ENGLISH,
    skip_suffixes=("/Print version", "/Printable version", "/Print Version"),
    work_namespaces=("0", "110"),  # 110 Wikijunior; the Cookbook (102) is thousands of single recipes
    roman_order=True,
)
