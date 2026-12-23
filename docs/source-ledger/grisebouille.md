# Grise Bouille (`grisebouille`) — source ledger

Adapter: `backend/oneshelf/sources/grisebouille.py`. Kind `comic`, capabilities `search, work, catalog, pages, latest`, LTR,
French with English translations for some series. Phase 2f (P2f-9). Read 2026-12-23 with curl from the cloud
(owner allowed the host for that machine), User-Agent
`OneShelf/2 (self-hosted reader; https://github.com/IPurplel/oneshelf-v2)`.

## 1. Licence, attribution, content
`/mentionslegales/`: "Sauf mention explicite sur certains articles, l'intégralité du contenu de ce site est placé
sous licence Creative Commons - Attribution - Partage dans les mêmes conditions 4.0 International." It asks for
credit to the author (Gee) with a link to grisebouille.net. `SourceInfo.attribution`:
"Gee, Grise Bouille — CC BY-SA 4.0". The legal page says nothing about automated access. `/no-ai/` is the author's
position on generative AI in making art; it states no rule about readers or crawlers. A post can carry its own
licence exception ("sauf mention explicite"); the adapter does not detect one.

**Content warning:** political satire, left-wing humour and some crude language; La Chaîne Météore describes itself
as "peu regardant sur la pudeur". The source is unrated (`rating_scheme=None`); the owner can hide it per profile.

## 2. robots.txt
`https://grisebouille.net/robots.txt`, 200, `text/plain`, stored as the fixture. The whole file:

```
User-agent: *
Disallow:
```

| Path | Verdict | Use |
|---|---|---|
| `/series/`, `/en/series/` | allowed | series names, descriptions, logos (search, work) |
| `/serie/<slug>/`, `/en/serie/<slug>/` | allowed | episode list (catalog) |
| `/<post>/`, `/en/<post>/` | allowed | image list of a post |
| `/<post>/<file>`, `/en/<post>/<file>` | allowed | page images |
| `/content/img/logo-<series>.png` | allowed | covers |
| `/feed.rss` | allowed | latest |

No Crawl-delay.

## 3. Limits and budgets
No published limit found; no 429 seen. One class `site` (1 req/s, burst 4, concurrency 2), our own choice. It covers
the images too, because they sit on the same paths as the posts and a post has up to about 30 of them.

## 4. Headers
Honest User-Agent, `Accept`, and `Referer` (the post) on page images. No Cookie or browser UA.

## 5. Capabilities
- Which series are comics is a table in `defaults.GRISEBOUILLE_SERIES` (French slug to English slug): Dépêches
  Melba, Cases noisette, Tu sais quoi ?, Chez les Grecs, La fourche, Comic trip, La Chaîne Météore, Superflu,
  G.B.B.U. News, novels, essays, podcast, songs, drawings and commissions are left out. A new series needs a new row.
- Search: series names and descriptions only, not post titles.
- Work: one per series. Units: the series page, oldest first. English units only for series with an English slug.
- Pages: every `<img>` in `<main>` whose path is under the post's own directory, in order. Images from other hosts
  (for example an FSFE banner) are left out.
- **Not kept:** the images' alt texts (they transcribe the panels; `PageDescriptor` has no field for them) and the
  HTML text boxes between panels (Chez les Grecs tells part of the story there, so those episodes lose narration).
- Latest: `/feed.rss` (200, `application/rss+xml`, about 74 KB, 10 posts, newest first, French; read 2026-12-23),
  one request, parsed with defusedxml. A post's first `<h1>` is "Series name (N)"; the name gives the series slug
  (G.B.B.U. by a small alias). Posts of other series (news, commissions) are left out; one row per series, one page.
  The cover is `/content/img/logo-<slug>.png`, the file `/series/` names (checked 2026-12-23 for every series).
- `resolve_url` accepts series URLs; a post URL does not say which series it belongs to.
- Not verified: image bytes and sizes (no image was downloaded), the live test (DNS lookup fails in the build
  sandbox, so the app's HTTP stack cannot run there).

## 6. Fixtures (`backend/tests/fixtures/sources/grisebouille/`), read 2026-12-23, CC BY-SA 4.0 (Gee)
Trimmed to `<title>` and `<main>`; lists cut to a few entries.
- `robots.txt` — /robots.txt
- `series.html`, `en-series.html` — /series/, /en/series/
- `serie-comic-trip.html`, `en-serie-frying-panels.html` — /serie/comic-trip/, /en/serie/frying-panels/
- `post-pinocchiogpt.html`, `post-en-pinocchiogpt.html` — /pinocchiogpt/, /en/pinocchiogpt/
- `post-s01e01.html` (file name with spaces) — /s01e01/
- `post-jaime-le-logiciel-libre.html` (external banner) — /jaime-le-logiciel-libre/
- `feed.rss` — /feed.rss, 6 of the 10 items, each description cut to its `<h1>`

## 7. Live bench numbers
Home server, not yet run.

## 8. Open items
Run `ONESHELF_LIVE=1 pytest -m live tests/live/test_live_grisebouille.py` on the home server.
