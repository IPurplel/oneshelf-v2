"""The wikis the adapter can read: one description per source id. All share the export family
``dumps.wikimedia.org/other/mediawiki_content_current/<db>/``.

Hosts, classes, export URL and limits are in ``settings.defaults`` under the project's ``prefix``; a limit a
project does not set itself is Arabic Wikisource's (``WIKISOURCE_*``).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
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
ARWIKIQUOTE = WikiProject(
    source_id="arwikiquote",
    db="arwikiquote",
    prefix="ARWIKIQUOTE",
    name="ويكي الاقتباس · Arabic Wikiquote",
    label="Wikiquote",
    language="ar",
    direction="rtl",
    site="ar.wikiquote.org",
    attribution="مساهمو ويكي الاقتباس — CC BY-SA 4.0",
    credit="المصدر: ويكي الاقتباس",
    truncated="تتمة النص على ويكي الاقتباس: ",
    wiki_name="Arabic Wikiquote",
    dialect=replace(wikitext.ARABIC, keep_first=frozenset({"اقتباس", "quote"})),
)
ENWIKIQUOTE = WikiProject(
    source_id="enwikiquote",
    db="enwikiquote",
    prefix="ENWIKIQUOTE",
    name="Wikiquote (English)",
    label="Wikiquote",
    language="en",
    direction="ltr",
    site="en.wikiquote.org",
    attribution="Wikiquote contributors — CC BY-SA 4.0",
    credit="Source: Wikiquote",
    truncated="The rest of the text is on Wikiquote: ",
    wiki_name="Wikiquote",
    dialect=replace(wikitext.ENGLISH, keep_first=wikitext.ENGLISH.keep_first | {"quote"}),
)
