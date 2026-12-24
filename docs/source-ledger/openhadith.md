# Open Hadith Data ledger (كتب الحديث التسعة)

> **Off by the owner's content rule (2026-12-24):** wholly religious, so switched off once at startup (`defaults.SOURCES_OFF_BY_POLICY`; see `docs/source-ledger.md`, "What belongs"). The owner can switch it back on in Settings.

Status: **implemented (2026-12-23).** Fixtures are trimmed real data. Live run pending on the home server
(`tests/live/test_live_openhadith.py`).

## 1. Identity and hosts
- Source id `openhadith`, package `backend/oneshelf/sources/openhadith/`, repository
  `https://github.com/mhashim6/Open-Hadith-Data` (branch `master`, last push 2022-07-30). Unrated, `book`, `ar`,
  `rtl`, read as EPUB.
- Host (`defaults.OPENHADITH_HOSTS`): `codeload.github.com` only. `github.com` is only linked to.
- Pinned commit (`defaults.OPENHADITH_REF`): `1515f6cba21efed20d8916bf55acef1dffa0d2d5` (`git ls-remote`,
  2026-12-23).

## 2. robots.txt
`codeload.github.com` publishes no robots.txt (as recorded for Standard Ebooks, 2026-12-23). From the build
sandbox `/robots.txt` answered 403 from the sandbox's own proxy, not from GitHub; a 4xx is "no rules" under
RFC 9309 either way.

| path pattern we request | capability | verdict |
|---|---|---|
| `/mhashim6/Open-Hadith-Data/tar.gz/{commit}` | index build | allowed (no robots file) |

## 3. Limits
No published rate limit. Our budget is 0.2 req/s, one at a time. The whole source is **one request** (39.8 MB),
at BACKGROUND priority, capped at `OPENHADITH_ARCHIVE_MAX_BYTES` (128 MiB); a member over
`OPENHADITH_CSV_MAX_BYTES` (64 MiB) is refused. The archive stays in `cache_dir/build/openhadith/` until the
index is installed, so a restart does not download it again. The repository is static: the index is rebuilt only
when the pinned commit changes. Honest UA, no cookie, no token.

## 4. Content
- Nine books, one folder each, no `kitab`/chapter field: Bukhari 7008, Muslim 5362, Abu Dawud 4590,
  Tirmidhi 3891, Nasa'i 5662, Ibn Majah 4332, Muwatta Malik 1594, Musnad Ahmad 26363, Darimi 3367 (62,169).
- We read one CSV per book, the one with tashkeel (`*_mushakkala*`): UTF-8, no header row, columns
  `number, hadith[, commentary]`. The commentary (tafsil) column is **not** used. Numbers run 1..N without gaps.
- Right-to-left marks (U+200F) around names and words, and stray control characters (mostly in the commentary),
  are removed and the double spaces collapsed; the result, diacritics dropped, equals the repository's own
  "without tashkeel" file for all 62,169 rows (checked 2026-12-23). No highlighting markup is made from the marks.
- One work and one unit per book; the EPUB has one XHTML file per `OPENHADITH_CHAPTER_HADITHS` (100) hadiths, with
  contents entries `الأحاديث a–b`. No covers. No `latest` (static).
- Search: titles and authors (no index needed), then FTS5 over the text without diacritics (normalised like
  OpenITI); a result names the chapters with the most matching hadiths.
- Index `{sources_dir}/openhadith_index.sqlite`, about 92 MB; built in about 18 s on the build sandbox from a
  local archive; search under 50 ms; Musnad Ahmad's EPUB (4.3 MB) built in 1.4 s, Bukhari's in 0.45 s.

## 5. Licence
The repository's `LICENSE`, verbatim:

> This Open-Hadith-Data project is made available under the Open Database License:
> http://opendatacommons.org/licenses/odbl/1.0/.
> Any rights in individual contents of the database are licensed under the Database Contents License:
> http://opendatacommons.org/licenses/dbcl/1.0/

The hadith texts are classical works. The README credits `github.com/ceefour/hadith-islamware` as the origin of
the CSV files. Attribution "Open-Hadith-Data (ODbL 1.0)" is the source's attribution string, and the EPUB carries
it (`dc:rights`, and a credit line with the source and licence links at the end). Downloads are allowed; the index
and EPUBs stay in the household (no public redistribution of the database).

## 6. Fixture provenance (`tests/fixtures/sources/openhadith/`)
The first 5 rows of each book's `*_mushakkala*` CSV of the pinned commit (same folder and file names), captured
2026-12-23 with curl from codeload; the commentary column is cut to 80 characters. Tests pack them into an
archive shaped like GitHub's.

## 7. Live bench numbers
Not run: the app's HTTP client does not trust the build sandbox's proxy certificate (not worked around). Run
`ONESHELF_LIVE=1 uv run pytest -m live tests/live/test_live_openhadith.py -s` on the home server.
