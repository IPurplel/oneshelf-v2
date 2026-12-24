# NASA e-books ledger

Status: **implemented (P2i-2) against trimmed real pages. Pages and files were read from the build machine with curl on
2026-12-24; a run through the app's own HTTP stack is pending on the home server (no DNS in the build sandbox).**

## 1. Identity and hosts
- Source id `nasa`, module `backend/oneshelf/sources/nasa.py`, homepage `https://www.nasa.gov/ebooks/`. Operator: NASA
  (U.S. government). Content type `book`, language `en`, unrated. History, aeronautics and space: fits "What belongs".
- Host (`defaults.NASA_HOSTS`): `www.nasa.gov` only. One class `site`: 1 req/s, burst 4, concurrency 2.
- Hosts that the NASA pages link to and this source does **not** use: `science.nasa.gov` (the Hubble and science
  e-books, 8 of the 24 cards), `www3.nasa.gov` (the EPUB of *Cave of the Winds*; its PDF on `www` is used),
  `ntrs.nasa.gov` (older titles on the "More Titles" pages).

## 2. robots.txt per path
`https://www.nasa.gov/robots.txt` (HTTP 200, 2026-12-24), the whole file:

```
User-agent: usasearch
Crawl-delay: 1
Allow: /

User-agent: *
Allow: /
```

OneShelf matches `*`: everything we request is allowed, no Crawl-delay.

| path we request | capability |
|---|---|
| `/ebooks/` | search, work, catalog |
| `/history/…`, `/aeronautics/…` (a book's page) | work, book_file |
| `/wp-content/uploads/…/*.epub`, `*.pdf` | book_file (download) |
| `/wp-content/uploads/…/*.{jpg,png,webp}?w=600` | covers |

## 3. Terms, quoted
`https://www.nasa.gov/nasa-brand-center/images-and-media/` (2026-12-24), "NASA Images and Media Usage Guidelines":

> NASA content – images, audio, video, and media files used in the rendition of 3-dimensional models, such as
> texture maps and polygon data in any format – generally are not subject to copyright in the United States. You may
> use this material for educational or informational purposes, including photo collections, textbooks, public
> exhibits, computer graphical simulations and Internet Web pages. This general permission extends to personal Web
> pages.

> News outlets, schools, and text-book authors may use NASA content without needing explicit permission, subject to
> compliance with these guidelines. NASA content used in a factual manner that does not imply endorsement may be used
> without needing explicit permission. NASA should be acknowledged as the source of the material. NASA occasionally
> uses copyright-protected material of third parties with permission on its website. Those images will be marked
> identified as copyright protected with the name of the copyright holder. NASA’s use does not convey any rights to
> others to use the same material. Those wishing to use copyright protected material of third parties must contact
> the copyright holder directly.

> The NASA Insignia, Logotype, identifiers, and imagery are not in the public domain. The use of the Insignia,
> Logotype and NASA identifiers is protected by law, and imagery is made available for use consistent with Media
> Usage Guidelines.

For us: household reading of the unaltered books, NASA named as the source in the attribution, no endorsement implied.
The insignia rules concern reuse of the marks, which OneShelf does not do. Downloads are on.

## 4. Required headers
`Accept: text/html` for pages. No cookie, no browser UA.

## 5. Capabilities verified
- **search**: the cards of `/ebooks/` (title, page link, cover) whose link is a `www.nasa.gov` `/history/` or
  `/aeronautics/` page: **16 books** (of 24 cards; the other 8 are on `science.nasa.gov`). The list is kept in memory
  for 24 h; an old copy serves if a refresh fails.
- **work**: the list entry plus the book page's meta description.
- **book_file**: EPUB from the book page if `www.nasa.gov` has one, else PDF. The card *Quieting the Boom* links to an
  article; its files are on the page the article links to (matched by the title's slug).
  Some card links redirect (same host) to a shorter address, e.g. *Probing the Sky*.
  Read on 2026-12-24: 12 books have an EPUB (all 12 downloaded: `validate_epub`, the package parser and the sanitiser
  accept every one; 2.5 to 36 MiB), 4 are PDF only (*Governing the Moon*, *NASA's Discovery Program* vol. 2, *NACA to
  NASA to Now*, *Cave of the Winds*; all 4 opened with pdfium, 107 to 556 pages). No redirect to another host.
- **latest**: absent. The list carries no dates.
- Not offered: the "More Titles" pages (`/aeronautics-e-books/`, the NASA History Series page) list many more books,
  several as PDF on `www.nasa.gov`; adding them is a separate decision.

## 6. Fixture provenance
`backend/tests/fixtures/sources/nasa/` (2026-12-24): `robots.txt` as served; `ebooks.html` five cards cut from
`/ebooks/` (scripts, SVG and layout attributes removed); `x15.html`, `cave.html`, `governing.html`, `quieting.html`,
`sonic-boom.html` the meta description and file or book links of each page; `tiny.pdf` copied from the OpenStax
fixtures. US government works.

## 7. Live bench numbers
Pending (home server).

## 8. Open items
None.

## 9. Downloads (phase 3)
Allowed (U.S. government works).
