# xkcd ledger

Adapter: `backend/oneshelf/sources/xkcd.py`. Kind `comic`, capability `pages`, LTR. Phase 2d (P2d-5).

## 1. Identity and hosts
- Source id `xkcd`, https://xkcd.com/, by Randall Munroe.
- `xkcd.com` (class `api`): strip list and strip JSON. `imgs.xkcd.com` (class `images`): strip images.

Terms, quoted 2026-12-22:
- /license.html: "This work is licensed under a Creative Commons Attribution-NonCommercial 2.5 License." and "you are
  **free** to copy and reuse any of my drawings (noncommercially) as long as you tell people where they're from."
- /json.html: "If you want to fetch comics and metadata automatically, you can use the JSON interface."

## 2. robots.txt per path
Read 2026-12-22 (cloud, Firecrawl; curl is blocked by the sandbox proxy). `https://xkcd.com/robots.txt`, HTTP 200,
`text/plain`, stored as `fixtures/sources/xkcd/robots.txt`:

```
User-agent: *
Disallow: /personal/

User-agent: GPTBot
Disallow: /
```

| Path | Verdict | Capability |
|---|---|---|
| `xkcd.com/archive/` | allowed | search, catalog, pages (strip list) |
| `xkcd.com/{n}/info.0.json` | allowed | pages |
| `imgs.xkcd.com/comics/{file}` | **not verified**, see below | pages, cover |

No Crawl-delay on `xkcd.com`.

`imgs.xkcd.com/robots.txt`: **HTTP status not determined**. WebFetch returned an empty page with no error;
Firecrawl returned no content (both proxy-side fetchers, twice for Firecrawl). No 401/403 was seen. No path on this
host was requested. The robots gate decides at runtime: 404/410 or an empty `text/plain` 200 allows; 401/403 or a
non-`text/plain` answer refuses every image (pages and cover then fail with `robots_disallowed`). The home server must
confirm this before the source counts as verified (section 8).

## 3. Limits and budgets
No published rate limit found on the pages read (/json.html, /license.html). Our own budgets (`XKCD_CLASSES`):
1 request/s, burst 3, concurrency 2 for each of `api` and `images`. The strip list is reused for 6 h
(`XKCD_INDEX_TTL_S`). A first-time page is two requests (strip JSON, image); image URLs are then kept in memory.

## 4. Required headers
None asked. Honest User-Agent; `Accept`, and `Referer` (the strip's page) on page images.

## 5. Capabilities verified
- search / catalog: `/archive/` opened 2026-12-22, 200, 3337 strips listed (newest 3340, 2026-12-21).
- pages: strip JSON opened for 1, 1416, 1506, 1525, 1608, 1663, 2198, 2765, 2916 and the current one (3340); 404
  answers 404. 1608 and 1663 have `"img": "https://imgs.xkcd.com/comics/"` (interactive, no file): left out with 404
  (`XKCD_NO_IMAGE_STRIPS`). The others above carry a static image despite having `extra_parts`. A strip with no
  image file that is not in the list is refused at fetch time (`not_found`) and left out until restart. The full catalogue was not scanned
  for more of them.
- image bytes: not fetched (robots of the image host not determined).
- cover: strip 1's image (`XKCD_COVER_URL`).
- latest (2026-12-23): xkcd is one work, so the Discover "latest" list is that work alone (the same listing as
  search, cover included), on page 1 only. It sends no request; new strips show up inside the work.

A unit is a volume of 100 strips, so the follow checker sees a new unit only when a new volume starts; new strips
in the newest volume appear as added pages. Alt text is not shown (the page contract has no caption field).

## 6. Fixture provenance
- `robots.txt`: https://xkcd.com/robots.txt, 2026-12-22, verbatim.
- `archive.html`: https://xkcd.com/archive/, 2026-12-22 (Firecrawl rawHtml, links made absolute by the fetcher),
  trimmed to 13 entries.
- `1.json`: https://xkcd.com/1/info.0.json, verbatim. `1663.json`: https://xkcd.com/1663/info.0.json, with
  `transcript`, `news` and `extra_parts.inset` emptied. CC BY-NC 2.5.

## 7. Live bench numbers
Pending (home server).

## 8. Open items
- Home server: `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_xkcd.py -s`; record the status of
  `imgs.xkcd.com/robots.txt` in section 2.

## 9. Downloads (phase 3)
Allowed: CC BY-NC 2.5, household non-commercial use.
