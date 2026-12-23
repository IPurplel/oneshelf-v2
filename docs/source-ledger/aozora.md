# 青空文庫 · Aozora Bunko ledger

## 1. Identity and hosts
- Source id `aozora`, https://www.aozora.gr.jp/, a volunteer-run library of Japanese literature.
- One host: `www.aozora.gr.jp` (host class `site`): the catalogue CSV under `/index_pages/`, each work's XHTML
  under `/cards/<person>/files/`. Some catalogue rows point at other sites; those works are not offered.

## 2. robots.txt per path
- `https://www.aozora.gr.jp/robots.txt`, read 2026-12-23 with curl and our User-Agent (200, `text/plain`), in full:
  `User-agent: Slurp` / `Crawl-delay: 20`; `User-agent: msnbot` / `Crawl-delay: 3000`;
  `User-agent: baiduspider` / `Crawl-delay: 3000`. There is no `*` group and no `Disallow`, so nothing applies to
  our user agent.

| Path we request | Verdict | Capability |
|---|---|---|
| `/index_pages/list_person_all_extended_utf8.zip` | allowed (no rule for us) | search, work, catalog |
| `/cards/<person>/files/<work>_<file>.html` | allowed (no rule for us) | book_file |

## 3. Limits, licence and terms
- No published rate limit found. Budget: `site` 0.5 req/s, burst 1, concurrency 1. The catalogue is one 2 MB
  download, re-read after 7 days; a book is one request.
- Terms, https://www.aozora.gr.jp/guide/kijyunn.html (青空文庫収録ファイルの取り扱い規準, read 2026-12-23):
  - copyright-expired works: "ファイルは、有償・無償であるかを問わず、自由に複製・再配布・共有することができます。"
    (free to copy, redistribute and share), and the file format and ruby notation may be changed;
  - "利用や複製・再配布・共有にあたって、青空文庫側は、これらの情報が削除されないことを希望します。" (please keep
    the edition and volunteer information): the EPUB ends with the page's 底本 / 入力 / 校正 block and the URL;
  - works still in copyright: reading and private copies only;
  - the catalogue CSV: "クリエイティブ・コモンズ 表示 4.0 国際 ライセンス" (CC BY 4.0).
- Only works whose flags say the copyright has expired are indexed and fetched: `作品著作権フラグ` and every
  person's `人物著作権フラグ` (translators included) must be `なし`.

## 4. Required headers
- Honest OneShelf User-Agent only. No key, login, cookie or Referer.

## 5. Capabilities verified
- Catalogue: downloaded 2026-12-23 (2,092,746 bytes zipped, 17 MB CSV, one row per work and person, 19,502 rows,
  17,840 works; 17,345 pass the copyright and on-site XHTML rules).
- XHTML: three works read 2026-12-23 (43017, 752, 789), all Shift_JIS, served as `text/html` with no charset, so
  the file's own declaration decides the decoding. UTF-8 files listed in the CSV are on other sites; the adapter
  still decodes them by declaration.
- EPUB: `lang="ja"`, horizontal, ruby kept, headings in the table of contents. Gaiji pictures become the JIS X
  0213 character named by their file (`gaiji/<plane>-<row>/<plane>-<row>-<cell>.png`); other illustrations are
  not downloaded and show as their alt text in `［］`.
- Latest: from the local index, newest release date (公開日) first; no request. An index built before the date
  was kept is rebuilt on the first request for the list (`catalog_building` meanwhile; search keeps working).
- No covers.

## 6. Fixture provenance (`backend/tests/fixtures/sources/aozora/`, all from 2026-12-23, curl)
- `list_person_all_extended_utf8.zip`: the header and 8 rows (6 works) of the real CSV, re-zipped.
- `43017_17431.html`: `/cards/000879/files/43017_17431.html`, unchanged but for line endings (Shift_JIS; git stores LF).
- `789_14547.html`: `/cards/000148/files/789_14547.html`, the body cut down to a heading and a few lines
  (gaiji, note, emphasis); head and colophon unchanged.

## 7. Live bench numbers
- Not measured. Offline on the downloaded files: the index rows parse in 0.7 s; 吾輩は猫である (850 KB of XHTML)
  becomes an EPUB in 0.2 s.

## 8. Open items
- Run `tests/live/test_live_aozora.py` on the home server.
- Vertical text and illustrations are not done.

## 9. Downloads (phase 3)
- Allowed: only copyright-expired works, which the terms let anyone copy.
