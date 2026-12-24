# Green Tea Press ledger

## 1. Identity and hosts
- Source id `greentea`, https://greenteapress.com/, the small press of Allen B. Downey: free computing and
  statistics textbooks, written by him and co-authors.
- One host: `greenteapress.com` (host class `site`). `www.greenteapress.com`, `allendowney.github.io` and
  `leanpub.com` are never requested.
- What belongs (owner rule): textbooks, no religious content.

## 2. robots.txt per path
- https://greenteapress.com/robots.txt, fetched 2026-12-24, HTTP 200 `text/plain`, verbatim (fixture
  `robots-greenteapress.txt`):

```
User-agent: * 
Crawl-Delay: 10
# WordPress internal PHP files: not pages; they return errors when requested
# directly (Search Console 5xx report, 2026-10-25). CSS and JS there stay crawlable.
Disallow: /wp/wp-includes/*.php$

Sitemap: https://greenteapress.com/wp/wp-sitemap.xml
```

- No group names OneShelf, so `*` applies.

| Path requested | Verdict | Capability |
|---|---|---|
| `/{dir}/{book}.pdf` (the 11 files of `defaults.GREENTEA_BOOKS`) | allowed | book_file |

- Crawl-delay 10: honoured (class `site` = 0.1 request per second). The `/wp/` book pages are not requested by
  the app; they are only the "open on the source" links.

## 3. Limits and budgets
- No published rate limit beyond Crawl-delay 10. `GREENTEA_CLASSES`: 0.1/s, burst 1, concurrency 1.
- Consequence: a cold open may wait up to 10 s behind the robots fetch or another download.

## 4. Required headers
- None asked. Our honest User-Agent only.

## 5. Capabilities verified
- search, work, catalog: a fixed list, no request.
- book_file: on 2026-12-24 each of the 11 files answered 200 `application/pdf` to our User-Agent (0.4 to 6.4 MB,
  about 21 MB together) and opened in pypdfium2.
- Not offered: latest, pages, covers (each cover would take its own 10 s slot; covers exist on the site).

## 6. Licences (as the PDF of each book states them, read 2026-12-24)

| File | Licence in the PDF |
|---|---|
| `thinkpython2/thinkpython2.pdf` | "Permission is granted to copy, distribute, and/or modify this document under the terms of the Creative Commons Attribution-NonCommercial 3.0 Unported License" |
| `thinkstats2/thinkstats2.pdf` | "... Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License" |
| `thinkdsp/thinkdsp.pdf` | "... Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License" (the web page says BY-NC 3.0) |
| `complexity2/thinkcomplexity2.pdf` | "Permission is granted to copy, distribute, transmit and adapt this work under a Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License" |
| `thinkjava7/thinkjava2.pdf` | "... under the terms of the Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License" |
| `thinkdast/thinkdast.pdf` | "... Creative Commons Attribution-NonCommercial-ShareAlike 3.0 Unported License" |
| `matlab/PhysicalModelingInMatlab4.pdf` | "... Creative Commons Attribution-NonCommercial 4.0 International License" |
| `thinkos/thinkos.pdf` | "... Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License" (the web page says BY-NC 3.0) |
| `thinkcpp/thinkCScpp.pdf` | "Permission is granted to copy, distribute, transmit and adapt this work under the Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International License" |
| `thinkocaml/thinkocaml.pdf` | "... under the terms of the GNU Free Documentation License, Version 1.1 or any later version published by the Free Software Foundation; with no Invariant Sections, no Front-Cover Texts, and with no Back-Cover Texts." |
| `semaphores/LittleBookOfSemaphores.pdf` | "... Creative Commons AttributionNonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)" |

- The site's home page: "Our books are available under free licenses that allow you to copy and distribute the
  text". No separate terms-of-use page is linked (only a privacy policy).
- None is NoDerivatives. The files are served unaltered; the licence is shown first in each description.
  NonCommercial: household use only.

## 7. Fixture provenance
- `robots-greenteapress.txt`: the live file, 2026-12-24, unchanged.
- `tiny.pdf`: a copy of `fixtures/sources/openstax/tiny.pdf` (our own test file, no Green Tea Press content).

## 8. Live bench numbers
- Not run (home server).

## 9. Downloads (phase 3)
- Allowed: every listed licence permits copying for non-commercial use.

## 10. Open items
- Not listed, because greenteapress.com holds no PDF of them (online on allendowney.github.io, or sold
  elsewhere): Think Python 3e, Think Stats 3e, Think Bayes 2e, Modeling and Simulation in Python, Data
  Structures and Information Retrieval in Python, Elements of Data Science. Adding `allendowney.github.io`
  (HTML built into EPUB) is an owner decision.
- Older editions still on the site but not linked from the current book pages (Think Bayes 1e, How to Think Like
  a Computer Scientist) were left out.
- The list is fixed: a new or moved book is a change to `defaults.GREENTEA_BOOKS`.
