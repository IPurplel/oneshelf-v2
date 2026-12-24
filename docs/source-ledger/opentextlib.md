# Source ledger: Open Textbook Library (`opentextlib`)

**Status: not added (2026-12-24).** The library is a catalogue that links to books held by other sites
("a comprehensive referatory that points to open textbooks", its FAQ). In a sample of 40 books, no format
file was on `open.umn.edu`, so there is nothing to read in the app from an allowed host. No code, host or
defaults block was added.

## 1. Identity and hosts
- https://open.umn.edu/opentextbooks, University of Minnesota, Open Education Network.
- Catalogue API: `GET /opentextbooks/textbooks.json?page=N`, 10 books a page, `links.total_count` 2061,
  `links.total_pages` 207 (2026-12-24). Each book has `license`, `copyright_year` and `formats[]`
  (`type`, `url`).

## 2. robots.txt
`https://open.umn.edu/robots.txt`, read 2026-12-24, verbatim:

```
Sitemap: https://open.umn.edu/sitemap.xml.gz
License: https://open.umn.edu/opentextbooks/license.xml
User-agent: *
Allow: /
Crawl-delay: 120

User-agent: bytespider | byte spider | bytedance
Disallow: /
```

Everything we would use is allowed. The Crawl-delay is 120 seconds, so reading all 207 pages takes about
7 hours.

## 3. Licence and terms
`https://open.umn.edu/opentextbooks/license.xml`, verbatim:

```
<rsl xmlns="https://rslstandard.org/rsl">
  <content url="/">
    <license>
      <permits type="usage">all</permits>
      <payment type="attribution">
        <standard>https://creativecommons.org/licenses/by/4.0/</standard>
      </payment>
    </license>
  </content>
</rsl>
```

Page footer: "Except where otherwise noted, content on this site is licensed under a Creative Commons
Attribution 4.0 License". No separate terms-of-use page is linked from the front page. Book licences are per
book (mostly CC; the FAQ says new CC ND books are no longer accepted).

## 4. Where the files are (the reason)
Sample: API pages 1, 60, 120 and 170 (40 books, about 2 % of the catalogue). Books with a format URL on
`open.umn.edu`: **0**. The URLs point to many hosts, among them Pressbooks sites (`*.pressbooks.pub`,
`open.lib.umn.edu`), LibreTexts, OpenStax, Open Book Publishers, university and author pages, Amazon and
Lulu. Many are web pages and not files. The sample had no direct PDF or EPUB on a host the app may use for
this source.

## 5. Open items
- Owner: adding this catalogue would need other hosts allowed, each with its own robots and terms check.
  Those sites are better judged as sources of their own.
