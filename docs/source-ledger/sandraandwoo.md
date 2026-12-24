# Sandra and Woo ledger

Adapter: `backend/oneshelf/sources/sandraandwoo.py`. Kind `comic`, capability `pages`, LTR, English. P2i-7.

## 1. Identity and hosts
- Source id `sandraandwoo`, https://www.sandraandwoo.com/, written by Oliver Knörzer, drawn by Puri Andini.
- One host, one class (`site`): `www.sandraandwoo.com` (archive, posts, strip images).

## 2. Licence, verbatim
`/about/`, heading "License", read 2026-12-24 (cloud, curl):

> Sandra and Woo is published under the Creative Commons Attribution-NonCommercial-NoDerivs 3.0 Unported License.
> This means you are free to share the comic strips, that means to copy, distribute and transmit them under the
> following conditions:
> Attribution: You must attribute the creators and the source of the comic strip. This means you aren't allowed to
> remove the creator names and the website url near the bottom of the comic strip. If you want to use a cropped piece
> of a comic strip, the same information must be put as a text next to the image. In online publications, an
> additional link to https://www.sandraandwoo.com/ must be provided.
> Noncommercial: You may not use the comic strip for commercial purposes.
> No derivative works: You may not alter, transform, or build upon the comic strip.
> [...]
> This free license only applies to the comic strips written by Oliver Knörzer (Novil) and drawn by Puri Andini
> (Powree). It doesn't apply to all other pieces of content found on our websites.

The same page's FAQ refuses fan translations (the English and German texts may not be changed) and says the authors
do not like seeing large parts of the comic on other websites. OneShelf is a household's private reader, not a
website; strips are fetched only as they are read or downloaded by that household.

How we meet it: page images are the site's own files, not re-encoded; the source shows "Sandra and Woo by Oliver
Knörzer & Puri Andini — CC BY-NC-ND 3.0" and links the site. The cover is strip 1 centred on a 2:3 canvas
(`core.coverpad`) so the shelf's frame crops nothing off it. Only strips are listed (section 4).

## 3. robots.txt
Read 2026-12-24 (cloud, curl), HTTP 200, `text/plain`, stored as `fixtures/sources/sandraandwoo/robots.txt`, whole:

```
User-agent: ia_archiver
Disallow: /
```

`/archive/`, `/{yyyy}/{mm}/{dd}/{slug}/` and `/comics/{file}` are allowed for us. No Crawl-delay.

## 4. Content and capabilities
- What belongs: a comic about a girl and her raccoon. Some strips are tagged "religion" (66 posts on 2026-12-24,
  satire and everyday topics); the comic is not a religious source.
- `/archive/` (about 413 KB): one table per year. 1359 rows are titled `[number] …` (numbers up to 1340; a few are
  reused, and 142 is "142 A" and "142 B"). Those are the strips. Left out: `[Artwork]`, `[Fanart]` (by readers),
  `[Filler]`, news posts, and the one unnumbered comic post "Monkey Facts".
- A unit is a year (`y2008` …). A page is one post: its HTML gives the image (`div#comic img`, under `/comics/`).
- search: the comic's title and authors (no request) or strip titles (the archive list).
- latest: the work itself, no request. `/feed/` was read once: its five newest items (15 Feb 2026 back) are news
  posts with no new strip, and for a one-work source a feed cannot add an entry, so the adapter does not read it.
- German strips (`/woode/`) are not included.

## 5. Limits and budgets
No published rate limit found. Our own budget (`SANDRAANDWOO_CLASSES`): 1 request/s, burst 3, concurrency 2. A
first-time page is two requests (post, image); image addresses are then kept in memory. The archive is reused for 6 h.

## 6. Required headers
None asked. Honest User-Agent; `Accept`, and `Referer` (the strip's post) on page images.

## 7. Fixtures (`backend/tests/fixtures/sources/sandraandwoo/`), taken 2026-12-24
- `robots.txt`: whole.
- `archive.html`: `/archive/` cut to the year headings, tables and 18 rows.
- `post_0001.html`, `post_0020.html`: the `div#comic` of two posts, with a minimal wrapper.
- Image bytes are stand-ins made in the tests.

## 8. Not verified
Not run on the home server. One strip image (strip 1, PNG 980x331) was fetched live; the full catalogue's posts were
not opened one by one, so a post without a `div#comic` image is refused when its page is read (`unavailable`).
