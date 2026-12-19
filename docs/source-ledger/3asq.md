# 3asq (العاشق) ledger

Status: **implemented against ported fixtures; home-server verification (step 0) NOT yet run.** Nothing in
sections 2 and 5 is a verified fact until the checklist in section 8 is done on the home server. The cloud build
environment cannot reach `3asq.online`.

## 1. Identity and hosts
- Source id `3asq`, module `backend/oneshelf/sources/threeasq.py`, homepage `https://3asq.online/`. A Madara
  (WordPress) manga site; operator unknown. Unrated source (O-8).
- Allowlisted host: exactly `3asq.online` (`defaults.THREEASQ_HOSTS`). Images are expected on the same host under
  `/wp-content/uploads/`; an image on any other host fails with `forbidden_host` for that page only and the host
  must be recorded here for an owner decision (never widened implicitly).
- Host classes (`defaults.THREEASQ_CLASSES`):

| class | matches | budget |
|---|---|---|
| `site` | `3asq.online` except `/wp-content/uploads/` | 1 req / 3 s, burst 3, concurrency 2 |
| `uploads` | `3asq.online` path `/wp-content/uploads/` | 2 req/s, burst 4, concurrency 2 |

## 2. robots.txt per path
**Not yet fetched** (cloud environment blocked, 2026-12-19). v1's ledger claimed robots allowed
`ajax/chapters`, but v1 had no runtime robots check, so that is a claim, not evidence.

| path pattern we request | capability | verdict |
|---|---|---|
| `/?s={q}&post_type=wp-manga`, `/page/{p}/?s=…` | search | not verified |
| `/manga/{slug}/` | work | not verified |
| `/manga/?m_orderby=latest`, `/manga/page/{p}/?m_orderby=latest` | latest (E43, phase 2) | not verified (V-6: expected allowed; home-server check pending) |
| `POST /manga/{slug}/ajax/chapters/?t={n}` | catalog | not verified |
| `/manga/{slug}/{chapter}/` | pages (descriptor) | not verified |
| `/wp-content/uploads/…` | pages (images), covers | not verified |

Crawl-delay: not verified. Fallbacks that apply automatically through the RobotsGate (ARCHITECTURE section 7.3):
search disallowed -> URL paste only; `ajax/chapters` disallowed -> the adapter reads `li.wp-manga-chapter` from
the work page HTML if it holds a list (implemented and tested), else `list_units` re-raises
`robots_disallowed` and the source is search + "open on 3asq" only. A Crawl-delay clamps both classes.
Robots fixtures for the integration tests: `tests/fixtures/sources/3asq/robots-{allow-all,disallow-search,disallow-ajax,crawl-delay}.txt`
(synthetic, not copies of the site's file).

## 3. Limits and budgets
No published limit. v1 ran 20 requests/minute with concurrency 1 for everything and never saw a complaint; v2
keeps `site` at 1 req / 3 s (the same 20/min) and gives static uploads their own class so a chapter's images no
longer wait behind HTML requests. No 429 / `Retry-After` behaviour observed yet (not verified).

## 4. Required headers
- Sent by the adapter: `Accept: text/html` on pages; for `ajax/chapters`: `X-Requested-With: XMLHttpRequest`
  and `Referer` = the work URL (the same request the site's own page makes); for images: `Referer` = the chapter
  page URL. All within SourceHttp's fixed allowlist (Accept, Accept-Language, Referer, X-Requested-With).
- Never sent: `User-Agent` override (SourceHttp sets the honest OneShelf UA), `Cookie`, `Sec-*`, client hints.
- The adapter calls the chapter list with a POST and an empty body; it is a read, so `idempotent=True`.

## 5. Capabilities verified
Verified **only against fixtures** (offline, `tests/unit/sources/test_threeasq.py`); live: **not verified**.
- search: card selector `div.c-tabs-item__content`, title/link `div.post-title a[href*='/manga/']`, cover
  `div.tab-thumb img` (`data-src` preferred, the theme placeholder `dflazy` is ignored), alt names/author from
  `.mg_alternative` / `.mg_author`, next page from `a.nextpostslink` / `a.next.page-numbers` / `link[rel=next]`
  (the next-link selector is a Madara convention, not seen in any fixture: verify live).
- latest (E43, phase 2, P2-6): page 1 `GET /manga/?m_orderby=latest`, page p `GET /manga/page/{p}/?m_orderby=latest`
  (class `site`, INTERACTIVE unless the caller passes a ticket). Cards `div.page-item-detail`; title/link
  `div.post-title a[href*='/manga/']` (the badge link to another site in the same `h3` is not matched), cover
  `div.item-thumb img` (`data-src` preferred; a card with an empty `item-thumb` keeps its listing with no cover),
  next page from the same next-link selectors as search, capped at `LATEST_MAX_PAGE` (10). Listings carry no
  author/alt names/type (the card has none): `content_type = manga`, filled in by the work page (E22/E23).
  Fixture `latest.html` (trimmed capture, see section 6). **Live check needed** (section 8): robots verdict for
  `/manga/?m_orderby=latest` (V-6), that page 2 uses `/manga/page/2/?m_orderby=latest`, and the next-link selector.
- work: `og:title`, `og:image`, `.description-summary .summary__content` else `og:description`, summary blocks
  for alternative names, type, author. The ported `series.html` is trimmed (og tags only); the summary-block
  mapping is tested against synthetic markup and **must be confirmed on a real page**.
- catalog: `li.wp-manga-chapter`, `a@href`, `span.chapter-release-date i` (Arabic dates parsed; relative dates
  such as "منذ يوم واحد" leave `published_at` unset). `?t=n` paging is the architecture's contract; v1's evidence
  is that the endpoint returned the whole list in **one** response. The adapter therefore ends the listing on an
  empty page **or** on a page with no new chapter slugs (a site that ignores `t` and repeats its list), which
  is recorded as complete. **Live check needed: does `t=2` return an empty page, the same list, or page 2?**
- pages: `div.reading-content img.wp-manga-chapter-img`, `data-src` else `src`, trimmed; `src=" https://…"` leading
  space handled. Version = first 12 hex of SHA-256 over the joined image paths.

## 6. Fixture provenance
All under `backend/tests/fixtures/sources/3asq/`, copied unchanged from v1 on 2026-12-19:

| file | origin (v1) |
|---|---|
| `search.html`, `series.html`, `chapters.html`, `chapters-lettered.html`, `chapter.html`, `latest.html` | `OneShelf-Adapters/adapters/official/oneshelf.3asq/tests/fixtures/` (trimmed captures of 3asq.online, 2026-09/10; `chapters-lettered.html` = Berserk, 404 entries) |
| `search-lazy.html`, `chapter-lazy.html`, `chapters-paged-1.html`, `chapters-paged-2.html` | `oneshelf/backend/plugins/official/oneshelf.3asq/tests/fixtures/` (v1 core repo; lazy-load markup captured 2026-10-30; paged lists are One Piece) |
| `chapters-end.html` | v1 `chapters-paged-end.html` (the empty list page: "ليس للمانجا أي فصول بعد."), renamed |
| `robots-*.txt` | written for these tests (synthetic) |

No personal data in any file. Terms of use of 3asq: not reviewed. Per v1's ledger 3asq is treated as a public
catalogue source, never an assumed licensed one.

## 7. Live bench numbers
Filled in by P6 (`bench_open.py --source 3asq`, target S-1a: first page <= 2.5 s median for a cold chapter).

## 8. Open items and home-server checklist (O-9)
Run `ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_arabic_sources.py -s` (writes JSON with
`ONESHELF_LIVE_REPORT`) on the home server and record, with date, **exact file contents** where stated:
1. `https://3asq.online/robots.txt` fetched with the OneShelf UA over plain httpx: status, content type, full
   body. Verdict for each path in section 2, and any `Crawl-delay`. A challenge page / 403 means the RobotsGate
   disallows everything: stop and report.
2. One search (Arabic query), one work page, the first two `ajax/chapters` responses (`t=1`, `t=2`; and `t=3`
   if page 2 is not empty), one chapter page and its first image, each with timing. Save the real pages as
   fixtures (strip nothing personal; there is none) and replace the synthetic work/next-link markup.
3. Confirm the selectors in section 5 still match; note whether any chapter image is off-host (record the host).
4. Whether a next-page link exists on page 1 of a broad search and which selector carries it.
Deciding items: robots verdicts (lead; fallbacks apply automatically), off-host image hosts (owner), O-8
(hidden sources per profile).

## 9. Downloads (phase 3)

Allowed (O-16). Chapter images at BACKGROUND priority within the `site` budget (robots and Crawl-delay still obeyed); stored as CBZ. Policy lives in `settings/defaults.py` (`SOURCE_DOWNLOADS_DEFAULT`, `DOWNLOADS_NEVER`), decided 2026-12-19, provisional.
