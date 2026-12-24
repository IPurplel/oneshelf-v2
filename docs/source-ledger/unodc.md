# UNODC Education for Justice comics ledger

**Not added (2026-12-24): the E4J pages that held the comics answer 404.** No adapter, no settings, no fixtures.

## 1. Identity and hosts
- Proposed id `unodc`: the UNODC Education for Justice (E4J) comic books for youth, as PDFs.
- Only host allowed for this work: `www.unodc.org`.

## 2. robots.txt
`https://www.unodc.org/robots.txt`, fetched 2026-12-24, HTTP 200, `text/plain`, User-Agent
`OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)`, verbatim:

```
User-agent: *
Disallow: /enl/
Disallow: /site-search*.html
Disallow: /unodc/site-search.html
Disallow: /unodc/en/site-search.html
Disallow: /unodc/search.html
Disallow: /unodc/en/search.html
Disallow:/frontdoor/
Disallow:/cgi-bin/
Disallow:/test/
Disallow:/multimedia/
```

`/e4j/` and `/documents/` are not disallowed. No Crawl-delay.

## 3. Limits and budgets
No published rate limit seen. No host class declared.

## 4. Required headers
None known.

## 5. Capabilities verified
None. Each of these answered HTTP 404 on 2026-12-24 (plain GET, 2 s apart):

- `/e4j/`, `/e4j/ar/index.html`, `/e4j/en/index.html`, `/e4j/zh/index.html`
- `/e4j/ar/secondary/comics.html`, `/e4j/en/secondary/comics.html`, `/e4j/zh/secondary/comics.html`
- `/e4j/en/secondary/`, `/e4j/en/secondary/index.html`, `/e4j/en/resources.html`
- `/documents/e4j/UNESCO/UNODC-UNESCO_Handbook_for_Primary_School_Teachers_English.pdf` (HEAD; a PDF a web
  search still lists under `/documents/e4j/`)

The host itself works (`/unodc/en/index.html`, `/unodc/en/youth/index.html` and `/unodc/en/legal.html` answered
200), and neither the home page nor the youth page links to E4J or to a comic. Search engines still list some of
these addresses, so their index is out of date. A web search also lists a comic PDF on `fun-corner.unodc.org`; that
host is not allowed for this work and was not requested.

## 6. Terms (`https://www.unodc.org/unodc/en/legal.html`, 2026-12-24), verbatim

"The United Nations grants permission to Users to visit the Site and to download and copy the information,
documents and materials (collectively, "Materials") from the Site for the User's personal, non-commercial use,
without any right to resell or redistribute them or to compile or create derivative works therefrom, subject to
the terms and conditions outlined below, and also subject to more specific restrictions that may apply to specific
Material within this Site."

## 7. Live bench numbers
None.

## 8. Open items
- Lead: whether to try again if UNODC republishes the comics on `www.unodc.org`, or to allow and check another
  official host (`fun-corner.unodc.org`: robots and terms not read).
