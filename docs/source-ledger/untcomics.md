# US Government Comics (UNT Digital Library) ledger

## 1. Identity and hosts
- Source id `untcomics`. Collection: <https://digital.library.unt.edu/explore/collections/GOVCOM/>, UNT Libraries
  Government Documents Department, UNT Digital Library (University of North Texas).
- One host, `digital.library.unt.edu`, one host class `site`: records, IIIF manifests, covers and page images.

## 2. robots.txt per path
Read 2026-12-24, HTTP 200, `text/plain`. We match `*`:

```
User-agent: *
Disallow: /stats/
Disallow: */stats/
Disallow: /feedback/
Disallow: */zoom/

Request-rate: 1/3
Crawl-delay: 3
```

The file also has groups that shut out named crawlers entirely (`Bytespider`, `ClaudeBot`, `meta-externalagent`,
`meta-webindexer`, `GoogleOther`) and `/*/m1/*` for `Baiduspider`. OneShelf is none of these.

| Path we request | Verdict | Capability |
|---|---|---|
| `/ark:/67531/<id>/manifest/` | allowed | pages |
| `/iiif/ark:/67531/<id>/m1/<n>/full/max/0/default.jpg` | allowed | pages |
| `/iiif/ark:/67531/<id>/m1/1/full/300,/0/default.jpg` | allowed | covers |

## 3. Limits and budgets
`Crawl-delay: 3` and `Request-rate: 1/3`. Declared: 1 request per 3 s, burst 1, concurrency 1, for everything.
This makes reading slower than on other comic sources: a page not yet prefetched can wait up to 3 s, and a list of
10 covers fills over about 30 s the first time. Never raise it.

## 4. Required headers
None asked for. Honest User-Agent; no cookies (the HTML pages set a `csrftoken`, which is not kept or sent).

## 5. Capabilities and the list offered
- search, latest, work, catalog: no request. The list is `sources/untcomics_works.py`.
- pages: the IIIF Presentation 2 manifest of the item, then each canvas picture from the IIIF image server
  (level 2). The library documents OAI-PMH and IIIF on the collection's API page; no key is needed.
- Fetched with curl only: the app's own stack was not run live (no DNS in the build sandbox).
- Manifest of `metadc2015666` (4 pages) and its first page (1500 px wide, 503 kB) fetched 2026-12-24.

### Rights
Terms of use (<https://digital.library.unt.edu/about/digital-library/policies/#terms-of-use>), verbatim:

> Items in the UNT Digital Library are protected by copyright, with all rights reserved, unless otherwise indicated.
> The contents of the UNT Digital Library are made publicly available by our contributing partners for use in
> research, teaching, and private study.

> Transmission or reproduction of materials protected by copyright beyond that allowed by copyright law requires the
> written permission of the copyright owners.

> When using items from the UNT Digital Library, please give proper credit to the contributing partner and the
> Digital Library.

**No record states "public domain"**: each carries only a general note pointing at those terms. "Public domain"
here is our reading of U.S. law (17 U.S.C. 105: no copyright in works of the U.S. government), applied to each
record, not a statement by the library. The attribution credits the Government Documents Department and the UNT
Digital Library.

### What is listed (from the 262 records of 2026-12-24)
191 items: 59 pamphlets (one work each) and 132 issues of PS, The Preventive Maintenance Monthly (one work,
1979-2000, the U.S. Army's maintenance magazine in comics form).

Left out:
- 30 records with the subject "Children's literature";
- 3 booklets that are plainly for children though not marked so: Jimmy Has More Fun (`metadc2015732`), The Perils
  of Pip (`metadc2015801`), The 9 Lives of El Gato (`metadc2015792`);
- Go to Grass (`metadc2015720`): its cover signs it "By Reg Manning", a commercial cartoonist;
- 13 Spanish-only records;
- Federal Reserve Bank of New York booklets not already counted above (not the federal government);
- records with a copyright notice: America the Beautiful, Andy Goes to the Parks, Captain America, Dennis the
  Menace, Fat Albert, Steve Canyon;
- commercial artists' or licensed characters: Joe Palooka, Li'l Abner (2), Dick Wingate, Pogo, Peanuts, Mark
  Trail (2), McGruff (3), Herblock, Drawing the Iron Curtain;
- not federal: National Urban League, Retired Officers Association;
- not comics: Businesslike Government, Meeting the Press, Political Cartoons in the 1848 Election Campaign,
  Day-Care Center Resource Allocation System.

The pamphlets' first pages (and every 20th PS issue's) were looked at; inner pages were not, so a borrowed
character or picture inside a booklet could have been missed. New records in the collection do not appear until
the list is regenerated.

## 6. Fixture provenance
- `tests/fixtures/sources/untcomics/manifest-metadc2015666.json`: the manifest of `metadc2015666`
  (2026-12-24), cut to two canvases, with annotations, thumbnails and metadata removed.

## 7. Live bench numbers
Not measured.

## 8. Open items
- Owner: keep PS Magazine (a maintenance magazine, 132 of the 191 items) or drop it.

## 9. Downloads (phase 3)
Allowed: U.S. government works, a copy for household reading.
