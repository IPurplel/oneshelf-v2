# Global Storybooks ledger

Status: **implemented (P2f-3, 2026-12-23)**. Repository files read 2026-12-23 with curl from the cloud. Live
verification on the home server pending (`backend/tests/live/test_live_storybooks.py`).

## 1. Identity and hosts
- Source id `storybooks`, module `backend/oneshelf/sources/storybooks.py`, homepage `https://globalstorybooks.net/`
  (shown, never requested). The African Storybook stories as republished by the Global Storybooks project: 40
  stories, the same 40 numbers in Arabic (vowelled, right to left) and English. Content type `book`, unrated,
  built into an EPUB on the server.
- Host (`defaults.STORYBOOKS_HOSTS`): `raw.githubusercontent.com` only, the project's public repositories
  `global-asp/storybooks-arabic`, `global-asp/storybooks-english` and `global-asp/gsn-imagebank` (branch `master`).
  `global-asp.github.io` (the published site) is never requested: the reader is only shown links to it.

| class | matches | budget |
|---|---|---|
| `site` | `raw.githubusercontent.com` | 2 req/s, burst 8, concurrency 2 |

No published rate limit was found; the budget is our own guess, sized so one book (a page and about a dozen
pictures of 20-90 KB) opens without a long wait. A 429 or `Retry-After` is honoured by the shared client.

## 2. robots.txt (read 2026-12-23)
- `https://raw.githubusercontent.com/robots.txt`: **404** (`404: Not Found`), so no rules are published
  (RFC 9309 2.3.1.3).
- `global-asp.github.io`: not read and not requested (the cloud session's network policy refuses the host).
  `github.com` and `api.github.com` are not used.

| path we request | capability | verdict |
|---|---|---|
| `/global-asp/storybooks-{arabic,english}/master/index.html` | search, work, catalogue | no rules published |
| `/global-asp/storybooks-{arabic,english}/master/stories/{ar,en}/NNNN/index.html` | work, book_file | no rules published |
| `/global-asp/gsn-imagebank/master/NNNN/MM.jpg` | book_file, covers | no rules published |

## 3. Terms and licence (quotes)
- `storybooks-arabic` about page: "القصص مرخصة بشكل علنًا مما يسمح لفريق القصص العربية القصيرة بإعادة استخدامها
  لجمهور العالم العربي."
- `global-asp/global-asp` README: "except where otherwise noted, all content is licensed under the Creative Commons
  Attribution 4.0 Licence", and translations are released under "either CC-BY or CC-BY-NC in accordance with the
  license of the original story".
- `gsn-imagebank` README: "All of the original images were released by the African Storybook under an open license.
  These modifications follow those licenses (either CC BY or CC BY-NC)."
- Per story (the licence link on each story page, all 80 pages read): 40 `CC BY 3.0`, 22 `CC BY-NC 3.0`,
  18 `CC BY 4.0`. A page with any other, no, or two different licences is refused.
- The repositories' `LICENSE` (MIT) covers the site's code. GitHub's own terms were not read for this ledger.
- Attribution: the work description and the book's last page name the writer, illustrator, translator and reader
  as the story page words them, with the licence, its link, the African Storybook source link and the story's page.

## 4. Data and capabilities
- `index.html` (one per language, about 35 KB): one card per story with title, level 1-5 and cover. Kept in memory
  for `STORYBOOKS_CATALOG_TTL_S` (one day). A list that cannot be read keeps its old copy (or leaves that language
  out) and is read again after 10 minutes.
- `search`: titles in both languages (Arabic folding, so vowel marks are not needed). No author search: the lists
  name no authors.
- Work key `NNNN`; one `one_shot` unit per language, `NNNN-ar` / `NNNN-en`. No `latest` list (no dates).
- Story page: `#textNN` sections, each one picture and the page's own text (`.def`; the parallel `.l1` text is
  ignored). Parsed as data only; the text is copied unchanged (vowel marks and their order kept) and escaped into
  the EPUB. Pictures must be `gsn-imagebank` JPEGs and pass `core.imagecheck`.
- EPUB: `lang`/`dir`/page progression `ar` right-to-left, `en` left-to-right; one file per page and a credits page.
- Not offered: the audio narration (on `globalstorybooks.net`), the other languages, the PDF links.

## 5. Fixtures (`backend/tests/fixtures/sources/storybooks/`)
| file | source | notes |
|---|---|---|
| `index-ar.html`, `index-en.html` | the two `index.html`, 2026-12-23 | trimmed to stories 0087, 0002, 0234 |
| `story-ar-0087.html`, `story-ar-0002.html`, `story-en-0087.html` | the story pages, 2026-12-23 | trimmed to the first three pages; language menu removed |
| `page.jpg` | synthetic (Pillow) | a blank 8x6 JPEG standing for every picture |

Checked once by hand against the full files: the parser reads all 80 story pages and both lists; the pictures of
stories 0087 and 0234 (18 files) pass `check_image`.

## 9. Downloads (phase 3)
Allowed (`storybooks: True`): CC BY / CC BY-NC, household non-commercial use.
