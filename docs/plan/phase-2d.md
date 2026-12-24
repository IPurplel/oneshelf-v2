# Phase 2d — Arabic Wikisource, OAPEN, OpenStax, Faded Page, xkcd

Owner ask 2026-12-22 (project thread): search the web widely for more sources to grow the library, readable inside
OneShelf, with no duplicates of sources we have. Research: project files `research/round4/` (SUMMARY.md and four
detail files). Same rules as phase 2b (`docs/plan/phase-2b.md` §0 adapter contract) and CLAUDE.md "Sources and
network". Model adapters: `sources/standardebooks.py` (EPUB), `sources/aco.py` (PDF), `sources/openiti/` (local
index + server-built EPUB), `sources/peppercarrot.py` (comic pages).

## 0. P2d-0 contracts (lead, done)
Stubs `sources/{wikisource,oapen,openstax,fadedpage,xkcd}.py`, registry, `_CAPS`, `SOURCE_ORDER`, settings and
downloads defaults, `hooks.ts` order. As in 2c, each package owns its own marked block in `settings/defaults.py`
(`# >>> P2d-N … # <<< P2d-N`) and may change hosts, classes and add constants there (the lead's values are
guesses from research). A class-name change must also be made in `_CAPS` and in the tests' class-name tables.
A package may turn its stub module into a package (`sources/<id>/__init__.py` exporting the class). Nothing
else in shared contracts; if one is wrong, stop and report.

Another thread is changing `sources/http.py`, `sources/robots.py` and cover code at the same time: do not edit
them. Shared code is used as-is.

## 1. File ownership
Package P2d-N owns `sources/<id>.py` (or `sources/<id>/`), its defaults block, tests `test_<id>*.py`, fixtures
`tests/fixtures/sources/<id>/**`, its live test, and ledger `docs/source-ledger/<id>.md` plus its row in
`docs/source-ledger.md`.

## 2. Packages
- **P2d-1 wikisource** (`book`, EPUB built on the server, RTL, Arabic). Source: the monthly MediaWiki content
  export `https://dumps.wikimedia.org/other/mediawiki_content_current/arwikisource/<date>/xml/bzip2/…xml.bz2`
  (verify the layout and pick the newest complete run; check SHA256SUMS). Never the live `/w/` API. Wikimedia
  User-Agent policy applies (honest UA with contact = project URL, no personal data); at most 1 connection.
  Download once (resumable `.part`, keep on `preempted`), stream-parse with bounded memory, build a local SQLite
  or JSON index of main-namespace texts (title, author if derivable, size, sub-pages) in `data_dir`; refresh at
  most monthly. Work = a text (with its sub-pages as units when it has them); `fetch_book` converts wikitext to a
  small sanitized RTL EPUB (headings, paragraphs, poetry lines; drop templates you can't render, never execute
  anything). Skip redirects, disambiguation, author/index/portal namespaces. Search over the local index.
- **P2d-2 oapen** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, PDF via the PDF worker). OAI-PMH `https://library.oapen.org/oai/request`
  (`ListRecords`, resumption tokens) harvested into a local index (title, authors, language, licence, PDF
  bitstream URL, size); robots `Crawl-delay: 10` is honoured by the stack, so harvest in the background and resume
  across restarts. List only records with an open licence and a PDF bitstream; Arabic records first for Arabic
  profiles. The REST API refused us (403): do not use it.
- **P2d-3 openstax** (taken out of the app on 2026-12-24, see `docs/source-ledger.md` "What belongs"; `book`, PDF). Catalogue JSON on `openstax.org/apps/cms/api/…` (books list with PDF URLs).
  **Gate:** read the robots.txt of every host the PDFs are served from. `assets.openstax.org/robots.txt` answered
  403 during research; our robots gate treats that as disallow-all. If the PDFs are only on such a host, STOP and
  report (no workaround). Licence per book in metadata.
- **P2d-4 fadedpage** (`book`, EPUB). Book list from `allbooks.php` (or another allowed listing) into a local
  index; `showbook.php?pid=` for details; EPUB via `link.php?file=<id>.epub` (verify). `/csearc2.php` is
  disallowed: search only the local index. Keep the "public domain in Canada" line in SourceInfo attribution.
- **P2d-5 xkcd** (`comic`, `pages`, LTR). JSON `https://xkcd.com/info.0.json` and `/<n>/info.0.json`; images on
  `imgs.xkcd.com` (check its robots). One work "xkcd"; units = volumes of 100 strips (newest volume partial);
  pages = the strips' images (alt text as page caption if the contract has a field for it; else skip). Skip
  strips without a static image (interactive ones). Search by strip title/number over a small local index.

Every package: TDD against recorded fixtures through `FakeSourceHttp`; one `live` test; ledger with robots verdict
per path (quote), terms quote, limits, fixture provenance. Run the backend gates before reporting.

## 3. Outcome
- P2d-3 OpenStax: not built. Every PDF is on assets.openstax.org, whose robots.txt answers 403 (our gate: disallow all). Contracts removed; ledger `docs/source-ledger/openstax.md` records it.
