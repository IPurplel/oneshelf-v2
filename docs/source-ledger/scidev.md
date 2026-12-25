# SciDev.Net ledger

## 1. Identity and hosts

- Source id `scidev`; https://www.scidev.net, run by SciDev.Net (CABI). Science-and-development journalism: news,
  features, investigations, opinion. Two editions are used: Middle East and North Africa (`/mena/`, Arabic) and
  global (`/global/`, English).
- One host, `www.scidev.net`, class `site`. Pictures sit on other hosts and are never requested.
- "What belongs" (2026-12-24): journalism for general readers, not a reference, academic or educational site. A work
  is one section of one edition; a unit is one article. Left out: sponsored content, multimedia, data graphics,
  "spotlight" link packages, and the practical guides (reference material).

## 2. robots.txt per path

Fetched 2026-12-24 (HTTP 200, `text/plain`), our User-Agent matched `*`:

```
User-agent: *
Disallow: /wp-admin/
Disallow: /global/wp-admin/
Disallow: /afrique-sub-saharienne/wp-admin/
Disallow: /america-latina/wp-admin/
Disallow: /asia-pacific/wp-admin/
Disallow: /sub-saharan-africa/wp-admin/
Disallow: /mena/wp-admin/

User-agent: NewsNow
Disallow:
```

| Path | Verdict | Used for |
|---|---|---|
| `/{mena,global}/content/<section>/feed/` (`?paged=N`) | allowed | catalog |
| `/{mena,global}/<section>/<slug>/` | allowed | book_file |

No Crawl-delay. The site is behind Cloudflare; no challenge was met. If one appears, it is not worked around.

## 3. Licence and limits

- Terms, English (`/global/content/policies.html`, 2026-12-24): "Unless otherwise stated, the copyright, database
  rights and similar rights in all material published on SciDev.Net are exclusively licensed to SciDev.Net. SciDev.Net
  makes the written content of this website available for use by others under a Creative Commons Attribution 3.0
  licence." Under "Creative commons": "If you wish to reproduce SciDev.Net material on another website, please make
  sure that: You have to credit our authors; You have to credit SciDev.Net with a link back to the original article
  and where possible include our logo with a link back to the homepage [...] If you want to also take images published
  in a story, you will need to confirm with the original source that you are licensed to use them. Some documents and
  photos have been published on this site with the permission of the relevant copyright owners (who are not
  SciDev.Net). All rights are reserved on these documents".
- Terms, Arabic (`/mena/content/policies.html`): "ويجعل موقع SciDev.Net المحتوى المكتوب على هذا الموقع متاحا
  للاستخدام من قبل الغير تحت رخصة المشاع الإبداعي 2.0." and "المشاع الإبداعي النِّسبَة 2.0".
- The page footers link `creativecommons.org/licenses/by/3.0/us/`. Each EPUB names the version of its edition's
  terms: 2.0 for Arabic, 3.0 for English.
- Each article page has a "republish" box inviting republication ("نشجعكم على إعادة نشر هذه المقالة"). The adapter
  reads a page only if it has that box.
- How this is met: text only (no pictures, captions or advertisements); author, date, article address, edition
  address, licence name and link in every EPUB. The logo is not included ("where possible").
- No published rate limit. Budget: 0.5 requests/s, burst 2, one at a time (`SCIDEV_CLASSES`).

## 4. Required headers

None. The shared honest User-Agent; Accept only. Cloudflare's cookie is not stored or sent.

## 5. Capabilities verified (2026-12-24)

- catalog: the section feeds answer RSS 2.0, ten articles a page, newest first; `?paged=N` pages them and a page past
  the end answers 404. Seen: news page 60 reaches 2016-2017, page 120 is 404. All 8 Arabic sections and the 7 English
  ones answer (there is no English analysis blog). Date filters (`?year=&monthnum=`) redirect, so there are no
  month works. `/wp-json/wp/v2/posts` is empty (articles are another post type); not used.
- book_file: one Arabic news article and one English feature parsed.
- the listing (2026-12-24, home server): the English news section holds more than 200 feed pages (the former cap
  stopped at 1,987 articles while page 200 still answered 200), at about 5 s a page. So each section's list is
  saved as `scidev_<edition>_<section>.json` in the source's data folder (written atomically). A section with
  nothing saved makes the reader wait for page 1 only; one background job per section (`Priority.BACKGROUND`)
  reads the older pages to the end of the feed (safety cap `SCIDEV_MAX_FEED_PAGES`), saving every
  `SCIDEV_SAVE_EVERY_PAGES` pages and resuming after the last one saved; once a day (`SCIDEV_REFRESH_S`), when the
  section is asked for, it reads page 1 onwards until a page ends in a known article.
- search: matches the collections' names only; article titles are not searched. latest: the collections, no request.
  No covers.

## 6. Fixture provenance

`backend/tests/fixtures/sources/scidev/`, from https://www.scidev.net on 2026-12-24, text CC BY:

- `feed_mena_news_p1.xml`: `/mena/content/news/feed/`, two items, descriptions and bodies removed.
- `article_ar.html`: `/mena/news/innovative-paint-generates-electricity-from-sunlight/` by حازم بدر, rebuilt from the
  title, byline, date and a few paragraphs with the page's class names.
- `article_en.html`: `/global/features/training-gaps-threaten-fistula-care-in-rural-liberia/` by Tina S. Mehnpaine,
  the same way, plus one advertisement box and one picture caption (to check they are dropped).

## 7. Live bench numbers

Not measured (home server).

## 8. Open items

- A long section takes many requests and many minutes to list in full (in the background; the work screen fills as
  it goes, and the follow check sees a newer article one check after the daily re-read).

## 9. Downloads (phase 3)

Allowed: CC BY text, credit and link kept inside the file.
