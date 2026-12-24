# Diesel Sweeties ledger

Adapter: `backend/oneshelf/sources/dieselsweeties.py`. Kind `comic`, capability `pages`, LTR, English. P2j-12.

## 1. Identity and hosts
- Source id `dieselsweeties`, https://www.dieselsweeties.com/, pixel webcomic by Richard Stevens 3 (@rstevens).
- One host, one class (`site`): `www.dieselsweeties.com` (strip pages `/archive/{n}`, images `/hstrips/…`).

## 2. Licence, verbatim
Read 2026-12-24 (cloud, curl). `/newreaders/`, `/archives/` and `/ebooks/`, footer:

> All content (c) 2000-2008 Richard Stevens 3
> [...] This work is licensed under a Creative Commons Attribution-NonCommercial 2.5 License.

`/follow/` and the current strip pages (`/ics/{n}/`), footer:

> © 2000-2069 @rstevens
> This work is licensed under a Creative Commons Attribution-NonCommercial 2.5 License, but don't be a dick about
> it, ok?

`/follow/`, note on licensing:

> If you'd like to republish any of my comics on your personal site, social media or feed, please do so with my
> blessing. I'd love to see it, but you don't even have to ask.
> However, If you want to republish any of my comics on a commercial website, please email me first.

The strip pages `/archive/{n}` carry no licence line, only "All content (c) 2000-2069 Richard Stevens 3".
The version on the site is 2.5 (not 3.0).

### Range offered
Only strips dated up to 2008, `#1`-`#2181` (`DIESELSWEETIES_LAST_STRIP`): the range every statement above covers.
The newer footers (© 2000-2069) read as if later strips (`#2182`-`#4000`, `/ics/`) were under the same licence
too; widening the range is the owner's decision, not taken here.

## 3. robots.txt
Read 2026-12-24: HTTP 200, `text/plain`, **empty** (0 bytes). Nothing is disallowed; no Crawl-delay.

## 4. What is read
- No index request: the strips are numbered without gaps in the address scheme, volumes of 100 are fixed.
- A page costs `/archive/{n}` (its image address, kept in memory) and the image, unaltered.
- Strip pages carry no date. The 2008 boundary was read from the images' `Last-Modified` (uploads are the evening
  before publication): `02181.png` Wed, 31 Dec 2008 03:55 GMT; `02182.png` Thu, 01 Jan 2009 01:42 GMT.
- Not offered: print strips (`/print/`), the PDF books, the 2016+ series (`/ics/`), the store.

## 5. Limits
No published limit. Our own choice: 1 request/s, burst 3, 2 concurrent.

## 6. Content
A comic for adults and teenagers (relationships, sex jokes, some strong language); not a children's work and not
religious. The source declares no rating scheme, as for xkcd.

## 7. Fixtures
`backend/tests/fixtures/sources/dieselsweeties/`, from `/archive/1` and `/archive/2181`, 2026-12-24, trimmed to
title, `og:image`, site logo and the strip image tag; `robots.txt` as served (empty).
