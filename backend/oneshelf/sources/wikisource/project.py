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


# The namespace names, template names and author parameters below are written from memory of MediaWiki and
# ProofreadPage localisation and were not checked against the real wikis (ledger section 12). The export's
# <siteinfo> gives the Page namespace's number for the names listed here; the number is only a fallback.
def _dialect(*, hidden: set[str], author: set[str], disambig: set[str]) -> wikitext.Dialect:
    """Centring and size templates are the same names as on the English wiki; verse templates are not known."""
    return wikitext.Dialect(
        keep_last=wikitext.ENGLISH.keep_last,
        keep_first=wikitext.ENGLISH.keep_first,
        author_params=frozenset(author),
        disambig=frozenset(disambig),
        hidden_ns=frozenset(hidden),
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
ARWIKIVERSITY = WikiProject(
    source_id="arwikiversity",
    db="arwikiversity",
    prefix="ARWIKIVERSITY",
    name="ويكي الجامعة · Arabic Wikiversity",
    label="Wikiversity",
    language="ar",
    direction="rtl",
    site="ar.wikiversity.org",
    attribution="مساهمو ويكي الجامعة — CC BY-SA 4.0",
    credit="المصدر: ويكي الجامعة",
    truncated="تتمة النص على ويكي الجامعة: ",
    wiki_name="Arabic Wikiversity",
    dialect=replace(
        wikitext.ARABIC,
        keep_last=wikitext.ARABIC.keep_last | {"لون"},
        keep_first=frozenset({"ipa", "اقتباس", "تنصيص", "د", "وإو"}),
        text_params=frozenset({"محتوى", "نص"}),  # definition and theorem boxes; links to another wiki
    ),
)
ENWIKIVERSITY = WikiProject(
    source_id="enwikiversity",
    db="enwikiversity",
    prefix="ENWIKIVERSITY",
    name="Wikiversity (English)",
    label="Wikiversity",
    language="en",
    direction="ltr",
    site="en.wikiversity.org",
    attribution="Wikiversity contributors — CC BY-SA 4.0",
    credit="Source: Wikiversity",
    truncated="The rest of the text is on Wikiversity: ",
    wiki_name="Wikiversity",
    dialect=replace(
        wikitext.ENGLISH,
        keep_last=wikitext.ENGLISH.keep_last | {"red", "tip", "hangingindent"},
        keep_first=wikitext.ENGLISH.keep_first | {"ic", "quote", "collapsetop", "cot"},
    ),
    skip_suffixes=("/Sidebar", "/sidebar"),  # navigation boxes, not lessons
    roman_order=True,
)
ESWIKISOURCE = WikiProject(
    source_id="eswikisource",
    db="eswikisource",
    prefix="ESWIKISOURCE",
    name="Wikisource (Español)",
    label="Wikisource",
    language="es",
    direction="ltr",
    site="es.wikisource.org",
    attribution="Wikisource contributors — CC BY-SA 4.0",
    credit="Fuente: Wikisource",
    truncated="El resto del texto está en Wikisource: ",
    wiki_name="Wikisource",
    dialect=_dialect(
        hidden={"archivo", "categoría"},
        author={"autor"},
        disambig={"desambiguación"},
    ),
    skip_prefixes=(
        "Autor:",
        "Portal:",
        "Índice:",
    ),
    scan_names=("Página", "Page"),
    scan_ns="102",
    roman_order=True,
)
DEWIKISOURCE = WikiProject(
    source_id="dewikisource",
    db="dewikisource",
    prefix="DEWIKISOURCE",
    name="Wikisource (Deutsch)",
    label="Wikisource",
    language="de",
    direction="ltr",
    site="de.wikisource.org",
    attribution="Wikisource contributors — CC BY-SA 4.0",
    credit="Quelle: Wikisource",
    truncated="Der Rest des Textes steht auf Wikisource: ",
    wiki_name="Wikisource",
    dialect=_dialect(
        hidden={"datei", "kategorie"},
        author={"autor"},
        disambig={"begriffsklärung"},
    ),
    skip_prefixes=(
        "Autor:",
        "Portal:",
        "Index:",
    ),
    scan_names=("Seite", "Page"),
    scan_ns="102",
    roman_order=True,
)
ITWIKISOURCE = WikiProject(
    source_id="itwikisource",
    db="itwikisource",
    prefix="ITWIKISOURCE",
    name="Wikisource (Italiano)",
    label="Wikisource",
    language="it",
    direction="ltr",
    site="it.wikisource.org",
    attribution="Wikisource contributors — CC BY-SA 4.0",
    credit="Fonte: Wikisource",
    truncated="Il resto del testo è su Wikisource: ",
    wiki_name="Wikisource",
    dialect=_dialect(
        hidden={"categoria"},
        author={"autore"},
        disambig={"disambigua"},
    ),
    skip_prefixes=(
        "Autore:",
        "Portale:",
        "Indice:",
    ),
    scan_names=("Pagina", "Page"),
    scan_ns="108",
    roman_order=True,
)
FAWIKISOURCE = WikiProject(
    source_id="fawikisource",
    db="fawikisource",
    prefix="FAWIKISOURCE",
    name="ویکی\u200cنبشته · Persian Wikisource",
    label="Wikisource",
    language="fa",
    direction="rtl",
    site="fa.wikisource.org",
    attribution="Wikisource contributors — CC BY-SA 4.0",
    credit="منبع: ویکی\u200cنبشته",
    truncated="ادامهٔ متن در ویکی\u200cنبشته: ",
    wiki_name="Persian Wikisource",
    dialect=_dialect(
        hidden={"پرونده", "رده"},
        author={"مؤلف", "نویسنده", "پدیدآورنده"},
        disambig={"ابهام\u200cزدایی"},
    ),
    skip_prefixes=(
        "پدیدآورنده:",
        "درگاه:",
        "فهرست:",
    ),
    scan_names=("برگه", "Page"),
    scan_ns="104",
    roman_order=True,
)
TRWIKISOURCE = WikiProject(
    source_id="trwikisource",
    db="trwikisource",
    prefix="TRWIKISOURCE",
    name="Wikisource (Türkçe)",
    label="Wikisource",
    language="tr",
    direction="ltr",
    site="tr.wikisource.org",
    attribution="Wikisource contributors — CC BY-SA 4.0",
    credit="Kaynak: Vikikaynak",
    truncated="Metnin kalanı Vikikaynak'ta: ",
    wiki_name="Turkish Wikisource",
    dialect=_dialect(
        hidden={"dosya", "kategori"},
        author={"yazar"},
        disambig={"anlamayrımı"},
    ),
    skip_prefixes=(
        "Kişi:",
        "Portal:",
        "Dizin:",
    ),
    scan_names=("Sayfa", "Page"),
    scan_ns="104",
    roman_order=True,
)
URWIKISOURCE = WikiProject(
    source_id="urwikisource",
    db="urwikisource",
    prefix="URWIKISOURCE",
    name="ویکی ماخذ · Urdu Wikisource",
    label="Wikisource",
    language="ur",
    direction="rtl",
    site="ur.wikisource.org",
    attribution="Wikisource contributors — CC BY-SA 4.0",
    credit="ماخذ: ویکی ماخذ",
    truncated="باقی متن ویکی ماخذ پر ہے: ",
    wiki_name="Urdu Wikisource",
    dialect=_dialect(
        hidden={"فائل", "زمرہ"},
        author={"مصنف"},
        disambig={"ضدابہام"},
    ),
    skip_prefixes=(
        "مصنف:",
        "باب:",
        "اشاریہ:",
    ),
    scan_names=("صفحہ", "Page"),
    scan_ns="250",
    roman_order=True,
)
