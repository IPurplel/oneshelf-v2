# NPS park history online books (`npshistory`): not added

Checked 2026-12-24 (cloud, curl, User-Agent `OneShelf/2 (self-hosted reader; ...)`). No code was written.

## 1. Why not added

- The collection named for this source is gone. `https://www.nps.gov/parkhistory/online_books/` answers 302 to
  `online_books/index.htm`, which answers 302 to `https://www.nps.gov/orgs/1220/index.htm` (Park History Program).
  Sampled paths under it (`series.htm`, `hh/index.htm`, `npsg/index.htm`, `fauna1/fauna.htm`, `kieley/index.htm`)
  redirect to the same page; `/history/history/online_books/hh/` answers 404. No HTML chapters were reachable.
- The replacement pages hold no book files. "Classic NPS Publications Series" publishes a CSV list
  (`/common/uploads/sortable_dataset/1220/.../nri-NPSHandbooksAndSeries.csv`, 223 rows). Its links are:
  179 `irma.nps.gov` (NPS DataStore), 40 `babel.hathitrust.org`, 2 `library.si.edu`, 2 without a web link.
  None is on `www.nps.gov`.
- "Special History Studies" and "Historic Resource Studies" also point to `irma.nps.gov/DataStore`.
- `irma.nps.gov` is not a host this package may use. It was not requested (no robots.txt, terms or file read).
  `npshistory.com` is not an NPS site and is not allowed; it was not requested.

## 2. Robots

`https://www.nps.gov/robots.txt` (HTTP 200), verbatim:

```
User-agent: *
Disallow: /ns/
Disallow: /search/
Disallow: /loader.cfm
Disallow: /*loader.cfm*
User-agent: bingbot
Crawl-delay: 5

Sitemap: https://www.nps.gov/sitemap.xml
```

## 3. Licence

Not verified. `https://www.nps.gov/aboutus/disclaimer.htm` answered HTTP 200 with a "Temporary Server Error (503)"
page twice, so no terms text was read. The CSV list includes university and third-party authors, so public-domain
status would have to be checked per book and not assumed from the host.

## 4. To revisit

Needs `irma.nps.gov` allowed (and possibly `irmafiles.nps.gov`, which serves DataStore page assets; file host not
verified), then its robots.txt, terms, listing and download behaviour read first.
