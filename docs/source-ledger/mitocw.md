# MIT OpenCourseWare ledger

Status: **implemented (P2i-16, 2026-12-24)**: whole textbooks as PDF, a fixed list of 15. Read from the cloud with
curl and our User-Agent; reading through the app was not tried against the live host.

## 1. Identity and hosts
- Source id `mitocw`, module `backend/oneshelf/sources/mitocw.py`, https://ocw.mit.edu/. Textbooks, English; content
  type `book`; reading direction `ltr`; unrated; no covers (course pictures carry their own rights).

| class | matches | budget |
|---|---|---|
| `site` | `ocw.mit.edu` | 0.2 req/s, burst 2, concurrency 1 |

## 2. robots.txt (read 2026-12-24)
`https://ocw.mit.edu/robots.txt`, 200 `text/plain`, whole file (fixture `robots.txt`):

```
User-Agent: *
Allow: /
Sitemap: https://ocw.mit.edu/sitemap.xml
```

| path we request | capability | verdict |
|---|---|---|
| `/courses/<course>/<file>.pdf` (the 15 files of the list) | book_file | allowed |

No Crawl-delay. Search, work and catalog send nothing.

## 3. Terms and licence
`https://ocw.mit.edu/pages/privacy-and-terms-of-use/` (200, "Last Updated: 08/11/2026"), quoted:

- "Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)" ... "You are free to: Share — copy and
  redistribute the material in any medium or format. Adapt — remix, transform, and build upon the material."
- "Attribution — You must give appropriate credit, provide a link to the license, and indicate if changes were made.
  You may do so in any reasonable manner, but not in any way that suggests the licensor endorses you or your use."
- "Noncommercial — You may not use the material for commercial purposes." "Share Alike — If you remix, transform, or
  build upon the material, you must distribute your contributions under the same license as the original."
- "“MIT”, “Massachusetts Institute of Technology”, and its logos and seal are trademarks ... Except for purposes of
  attribution as required by our Creative Commons License, you may not use MIT’s names or logos" (the name appears
  only to credit the source; no logo is used).
- "Non-commercial use means that users may not sell, profit from, or commercialize OCW materials or works derived
  from them." A household library sells nothing.

No clause on bots or downloading was seen on that page. The PDF is shown as published.

Per book (each resource page links `creativecommons.org/licenses/by-nc-sa/4.0/`, fixture `textbooks.tsv`):
- *Mathematics for Computer Science* and *Principles of Computer System Design* state CC BY-NC-SA **3.0** inside the
  PDF; the listing shows 3.0 for them.
- Some PDFs reprint the first publisher's notice (Zahn: "Copyright 1979, John Wiley & Sons ... Transferred to
  Author ... All rights reserved"; *Continuum Electromechanics*: MIT Press 1981 "All rights reserved"). OCW publishes
  these books under CC BY-NC-SA; for Roberge its page says the author "gave permission for the book to be published on
  OpenCourseWare under our license".

What belongs: mathematics, computing, physics and engineering textbooks; nothing religious.

## 4. Required headers
None asked. Our honest User-Agent; no cookie, referer or browser header.

## 5. Capabilities verified
- search, work, catalog: the fixed list in the adapter (no request).
- book_file: each of the 15 PDFs answered 200 `application/pdf` at the listed path on 2026-12-24 (4.0 to 80.2 MB,
  under `PDF_MAX_BYTES`; 162 to 1530 pages, under `PDF_MAX_PAGES`). Opened with pypdfium2.

How the list was made: OCW's "Open Textbooks" search runs on `learn.mit.edu` (not used; the old
`/course-lists/open-textbooks/` page is 404). Courses known to carry a textbook were checked one by one for an "Open
Textbooks" section on `/courses/<course>/download/`. **The list is not claimed to be everything OCW has.** Every book
here is offered as one whole-book PDF, so each is one unit; none needed chapter units. Left out: the *Electronic
Feedback Systems* video course manual (a companion to videos), second copies of the same book, and lecture or student
notes that OCW does not file as textbooks.

## 6. Fixture provenance
- `robots.txt`: the live file, 2026-12-24.
- `textbooks.tsv`: course, PDF path from its download page, licence link from its resource page, size in bytes of the
  PDF; all read 2026-12-24. No book content is stored.

## 7. Live bench numbers
Not measured.

## 8. Open items
- Live read on the home server (first open of a large book: *Classical Mechanics* is 80 MB).
- The list is kept by hand; a moved file shows as "not found" for that book until the list is updated.

## 9. Downloads (phase 3)
Allowed (`SOURCE_DOWNLOADS_DEFAULT`): CC BY-NC-SA, household non-commercial use.
