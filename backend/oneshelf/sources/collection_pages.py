"""Parse public reading pages. Never execute scripts or propagate publisher HTML to the reader."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from oneshelf.settings.defaults import CollectionWork
from oneshelf.sources import html as h
from oneshelf.sources.base import SourceError, UnitMeta

# Every chapter key must still satisfy the corresponding site's path rule after a restart.
_DATED = r"/[0-9]{4}/[0-9]{2}/[0-9]{2}/[\w-]+/?"
CONTENTS = {
    "rwayati": 'a[href*="/chapter-"]',
    "starzmanga": ".wp-manga-chapter a",
    "mangapark": 'a[href*="/read/"]',
    "hpmor": 'a[href*="/chapter/"]',
    "wanderinginn": ".chapter-entry .body-web a",
    "worm": ".entry-content a",
    "scribblehub": ".toc_w a",
    "honeyfeed": 'a[href^="/chapters/"]',
    "charles": "loc",
}


def is_chapter(sid: str, work: CollectionWork, url: str) -> bool:
    base = work["url"]
    if "count" in work:
        match = re.fullmatch(re.escape(base[:-5]) + r"_([1-9][0-9]{0,4})\.html", url)
        return bool(match and int(match[1]) <= work["count"])
    if sid not in CONTENTS:
        return url == base
    host = urlsplit(base).netloc
    path = urlsplit(base).path
    patterns = {
        "rwayati": re.escape(path.removesuffix("chapter-1") + "chapter-") + r"[0-9]+",
        "starzmanga": re.escape(path) + r"[\w-]+/",
        "mangapark": re.escape(path.replace("/manga/", "/read/")) + r"/chapter-[0-9]+(?:\.[0-9]+)?",
        "hpmor": r"/chapter/[0-9]+",
        "wanderinginn": _DATED,
        "worm": rf"(?:{_DATED}|/category/stories-[\w-]+/(?:%c2%ad)?[\w-]+/[\w-]+/)",
        "scribblehub": r"/read/"
        + re.escape(path.removeprefix("/series/").rstrip("/").replace("/", "-"))
        + r"/chapter/[0-9]+/",
        "honeyfeed": r"/chapters/[0-9]+",
        "charles": r"/comic/[\w-]+/",
    }
    return re.fullmatch(re.escape("https://" + host) + patterns[sid], url) is not None


def chapters(sid: str, work: CollectionWork, doc: h.HTMLParser) -> tuple[UnitMeta, ...]:
    base = work["url"]
    host = urlsplit(base).netloc
    links: dict[str, str] = {}
    for node in doc.css(CONTENTS[sid]):
        title = h.text(node)
        raw = title if sid == "charles" else node.attributes.get("href")
        if not raw:
            continue
        if sid == "worm" and raw.startswith(host + "/"):
            raw = "https://" + raw
        url = h.clean_url(raw, base, (host,))
        if not url or not is_chapter(sid, work, url):
            continue
        if sid == "charles":
            title = url.split("/")[-2].replace("-", " ").title()
        elif sid == "honeyfeed":
            title = h.text(node.css_first(".text-bold"))
        elif sid == "mangapark":
            title = node.attributes.get("title") or title
        elif sid == "rwayati":
            title = h.text(node.css_first("span:nth-child(2)")) or title
        if url not in links or sid == "hpmor":
            links[url] = title
    if sid == "scribblehub" and not doc.css_first('.toc_w[order="1"] a'):
        raise SourceError("parse_error", "Incomplete table of contents")
    if not links:
        raise SourceError("parse_error", "No readable chapters found")
    urls = list(links)
    if sid in ("starzmanga", "mangapark", "scribblehub"):
        urls.reverse()
    if sid == "rwayati":
        urls.sort(key=lambda u: int(u.rsplit("-", 1)[-1]))
    if sid == "mangapark" and not urls[0].endswith(("/chapter-0", "/chapter-1")):
        raise SourceError("parse_error", "Incomplete chapter list")
    units = []
    for i, url in enumerate(urls, 1):
        number = str(i)
        if sid == "starzmanga":
            number = url.split("/")[-2].replace("-", ".")
        if sid in ("rwayati", "mangapark"):
            number = url.rsplit("-", 1)[-1]
        units.append(
            UnitMeta(
                source_key=work["key"] + "|" + url,
                title=links[url] or number,
                number=number,
                availability="available",
            )
        )
    return tuple(units)


_TEXT = {
    "adab": "#work-body [data-excerpt-line]",
    "aldiwan": "#poemText .poem-line",
    "americanlit": ".story-description p",
    "paperrepublic": "article.readable p",
    "eastweb": ".field--name-body p",
    "hpmor": "#storycontent p",
    "wanderinginn": "article.twi-article p",
    "worm": ".entry-content p",
    "scribblehub": "#chp_raw p",
    "honeyfeed": 'div[id^="page-"] p',
    "rwayati": "[data-listen-text]",
    "wuxiabox": ".chapter-content",
    "wuxiaspot": ".chapter-content",
}


def paragraphs(sid: str, doc: h.HTMLParser) -> list[tuple[str, str]]:
    doc.strip_tags(["script", "style", "iframe", "noscript", "form", "nav", "video", "svg"])
    lines = []
    for node in doc.css(_TEXT[sid]):
        if sid in ("wuxiabox", "wuxiaspot", "rwayati"):
            lines.extend(node.text(separator="\n").splitlines())
        elif sid == "aldiwan":
            lines.append(node.text(separator=" ", strip=True))
        else:
            lines.append(h.text(node))
    blocks = []
    for line in lines:
        line = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", line).strip()
        if line and not re.fullmatch(r"(?:(?:Previous|Next|Last) Chapter\s*)+", line, re.I):
            blocks.append(("p", line))
    if not blocks:
        raise SourceError("parse_error", "Missing reading text")
    return blocks


_IMAGE = {
    "mangapark": "img[data-number]",
    "starzmanga": ".page-break img",
    "yanmar": 'img[src*="/comics/img/vol"]',
    "charles": ".comic img.attachment-post-thumbnail",
}


def image_allowed(sid: str, hosts: tuple[str, ...], url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    if parts.scheme != "https" or parts.netloc not in hosts or parts.fragment or parts.query:
        return False
    if any(part in (".", "..") for part in parts.path.split("/")):
        return False
    patterns = {
        "mangapark": r"/[\w-]+/[0-9.]+/[0-9]+\.webp",
        "starzmanga": r"/manga/[\w./-]+\.(?:jpg|jpeg|png|webp)",
        "yanmar": r"/ltc/global/about/history/comics/img/vol0[123]/[a-z0-9]+/[0-9]+\.jpg",
        "charles": r"/wp-content/uploads/[0-9]{4}/[0-9]{2}/[\w.-]+\.(?:jpg|jpeg|png|webp)",
    }
    return re.fullmatch(patterns[sid], parts.path, re.I) is not None


def images(sid: str, hosts: tuple[str, ...], base: str, doc: h.HTMLParser) -> tuple[str, ...]:
    result = []
    for node in doc.css(_IMAGE[sid]):
        if sid == "mangapark" and not (node.attributes.get("data-number") or "").isdigit():
            continue
        raw = node.attributes.get("data-src") or node.attributes.get("src") or ""
        url = h.clean_url(raw, base, hosts)
        if not url or not image_allowed(sid, hosts, url):
            raise SourceError("forbidden_host", "Unrecognised page URL")
        result.append(url)
    if not result:
        raise SourceError("parse_error", "No reading images")
    return tuple(result)
