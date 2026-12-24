# PositiveNegatives (`positivenegatives`)

Non-fiction comics about human rights, migration and health, made from research testimony. Belongs under the
"What belongs" rule: non-fiction comics, not religious.

## 1. Hosts and classes
- `positivenegatives.org` only (story pages and `/wp-content/uploads/`).
- Classes: `site` 0.5 req/s, burst 2, concurrency 2; `images` (`/wp-content/`) 1 req/s, burst 3, concurrency 2.

## 2. Robots
`https://positivenegatives.org/robots.txt`, read 2026-12-24 (HTTP 200), verbatim:

```
User-agent: Scrapy
Allow: /

User-agent: *
Disallow: /wp-admin/
Allow: /wp-admin/admin-ajax.php
```

Verdict: everything we request is allowed. No Crawl-delay.

## 3. Licence
Footer of every page read on 2026-12-24, verbatim (with a `rel="license"` link and badge to
`https://creativecommons.org/licenses/by-nc-nd/4.0/`):

> All our resources are published under a Creative Commons license unless otherwise stated.

No separate terms-of-use page is linked (the footer links contact, cookie policy and privacy policy).
How the app complies with CC BY-NC-ND 4.0: non-commercial home library; page pictures are served as downloaded,
never re-encoded or cropped; the credit and licence are on the source and on every work's description; the work
links back to its page, which carries the full credits. Covers are the first page, with a margin added so the
shelf does not crop it.

Left out because something states otherwise:
- `hooked-2`: "The copyright for this project is owned by the BBC, for usage please contact them directly."
- `amnesty-international-i-welcome/graphic-series`: "© Asia Alfasi/PositiveNegatives/Amnesty International".

## 4. The list of comics
`sources/positivenegatives_works.py`: 45 works (one per language edition), 932 pages counted on 2026-12-24.
Languages: ar, en, fr, es, pt-br, de, ru, ko, no, so, ny. Arabic: Almaz, Enrique's Shadow, Into Our Own Hands.

It is a checked list, not a crawl: the site's story tree mixes comics with animations, essays, concept art and
posters, and editions are not marked in a machine-readable way. So a new comic (and "latest") appears only when
the list is updated. To look for new ones: `/wp-json/wp/v2/story?per_page=100&page=1..4` (308 entries).

Also left out: comics published only as PDF (e.g. Migration Rhythms, Learning to Thrive, Long Covid Lives,
Drawing on Rights, Inclusive Urban Infrastructure, Youth, Violence and Conflict Transformation); the Portuguese
A Perilous Journey (its pages show no pictures); health posters (`teen-wellbeing`), reviews and concept art;
`nadias-story-2` (same story as `syrian-migration/nadias-story`).

## 5. Capabilities verified
- search, work, catalog, latest: the list above, no requests.
- pages: each listed story page was fetched on 2026-12-24 and showed pictures, either in a slider
  (`#myCarousel img`) or a WordPress gallery (`.gallery .gallery-item img`; the uploaded file is the name
  without the `-WxH` size). Spot-checked full files: `2018/03/NoraP01.jpg` (4.4 MB, 2480x3508, passes
  `core.imagecheck`), `2018/11/intro_lg_rev2.jpg` and `2020/10/00011-1.jpg` (HEAD 200). Not every picture file
  was downloaded.
- book_file: none.
- Not run live through `SourceHttp` (the build machine has no direct DNS; pages were read with curl and the adapter
  replayed over them: 932 pages, as listed).

## 6. Fixture provenance
Cut from story pages read on 2026-12-24 (first three pictures; scripts, comments and the page around them
removed); licence as above.
- `carousel-zein.html`: `/story/meet-the-somalis/zein/`
- `gallery-thumbs-nora.html`: `/story/into-our-own-hands/comic/`
- `gallery-sized-almaz-fr.html`: `/story/almaz/translations/french/`

## 7. Live bench numbers
Not measured (home server only).

## 8. Open items
- Some comics treat hard subjects (trafficking, abortion, female genital cutting, war); they are unrated, like
  other sources without a rating scheme. The owner decides whether that is right for every profile.
