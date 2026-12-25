# Source ledger

One ledger file per source in `docs/source-ledger/<source>.md`, written by the package that implements the
source (P2a: mangadex, gutenberg; P2b: 3asq, noorbook; phase 2: P2-1 webtoon, P2-2 tapas, P2-3 safahat,
P2-5 standardebooks — drafts by the phase-2 lead) and updated by P6 with the live bench numbers. A source
is not "done" until its ledger exists with the sections below filled in. This index is kept current by the
same package. CLAUDE.md "Sources and network" is the rulebook the ledgers record evidence for.

## What belongs (owner rule, 2026-12-24)

Read this before proposing or building a source. OneShelf is a library of things people read: novels and
stories, science and other non-fiction, poetry, and manga, manhwa and comics.

- **Yes:** general libraries and collections, even when some of their books are religious, tafsir included.
  "A library with novels, science books, a few tafsir books and a Qur'an" is added as usual.
- **No:** Quran sites (the Qur'an is not added as a book source), and sites whose content is wholly or mostly
  religious: tafsir, hadith, fiqh or fatwa collections, da'wah libraries. "A library where every book is tafsir
  or fiqh" is not added.
- **No:** children's stories (owner, 2026-12-24): a site that is wholly or mostly picture books and stories for
  children. Comics for all ages (Pepper&Carrot) stay, and so do general libraries that hold some children's books.
- **No:** educational, academic and reference sites (owner, 2026-12-24): textbooks and courses, scholarly books and
  papers, encyclopedias, almanacs and the like. General science books for readers (NASA e-books) are fine, and so is
  a general library that also holds some textbooks or scholarly books.
- **Language:** a source has Arabic, English or both (owner, 2026-12-24). It may have other languages beside them.
- **Mixed collections** are judged by what they hold, not by one title.
- These were live before the rules, fail them, and were taken out of the app on 2026-12-24. Do not add them back:
  - religious: IslamHouse, Open Hadith Data;
  - children's stories: حكايات ض (DADD), Global Storybooks, Let's Read;
  - educational, academic, reference: OpenStax, Siyavula, MIT OpenCourseWare, Green Tea Press, Wikibooks and
    Wikiversity (Arabic and English), OAPEN, arXiv, The World Factbook;
  - neither Arabic nor English: Aozora Bunko, Wolne Lektury, Ganjoor, Ebooks libres et gratuits, and Wikisource in
    Spanish, German, Italian, Persian, Turkish and Urdu.
- Removed for another reason: A Celebration of Women Writers refuses the app's client with a block page
  (`source-ledger/womenwriters.md`).
- What people had saved from a removed source stays: the shelf entry and the reading progress show, downloaded books
  open, and the rest says that its source was removed.

The other rules still apply on top: legal, official or openly licensed only; read in-app; robots and rate limits
as in CLAUDE.md.

## Index

The [collection ledger](collections.md) lists the additional sources, selected title counts, reader modes,
sample queries, verification scope and network policy. The host and file inventory is in
`backend/oneshelf/settings/collections.json`. One shared adapter handles these collections.


| Source | Ledger file | Robots verdict | Verified on |
|---|---|---|---|
| MangaDex | `source-ledger/mangadex.md` | not yet verified (O-5) | not yet verified |
| Project Gutenberg | `source-ledger/gutenberg.md` | partial: `/ebooks/search` disallowed, everything we use allowed | 2026-12-19 |
| 3asq (العاشق) | `source-ledger/3asq.md` | not yet verified (checklist in ledger section 8) | not yet verified |
| Noor Book (نور بوك) | `source-ledger/noorbook.md` | not yet verified (checklist in ledger section 8) | not yet verified |
| WEBTOON | `source-ledger/webtoon.md` | partial (cloud reading): search disallowed; work, episode API and viewer allowed for `*`; image CDN not verified; terms restrict scraping (O-11) | 2026-12-19 (cloud, WebFetch; exact file pending V-1) |
| Tapas | `source-ledger/tapas.md` | partial (cloud reading): `/search` and `/mature` disallowed; series info, episode list and episodes allowed; CDN not verified; terms restrict automated readers (O-12) | 2026-12-19 (cloud, WebFetch; exact file pending V-2) |
| Safahat (صفحات, Hindawi) | `source-ledger/safahat.md` | search, work and cookie-less EPUB through SourceHttp | cloud, see collection ledger |
| Internet Archive | `source-ledger/archive.md` | allowed: archive.org disallows only `/control/`, `/report/`; data node `ia800407.us.archive.org` robots 404 (allow) | 2026-12-20 (cloud, curl + Firecrawl) |
| OpenITI | `source-ledger/openiti.md` | allowed: `raw.githubusercontent.com/robots.txt` answers 404 (allow all) | 2026-12-20 (cloud, curl) |
| Arabic Collections Online | `source-ledger/aco.md` | allowed: aco.dlib.nyu.edu empty Disallow; mc.dlib.nyu.edu disallows only `/files/nyupress/pdfs/*.pdf` | 2026-12-20 (cloud, Firecrawl) |
| Pepper&Carrot | `source-ledger/peppercarrot.md` | allowed: disallows only `/cache/`, `/extras/temp/`, `index-maintainance.html` | 2026-12-20 (cloud, Firecrawl) |
| xkcd | `source-ledger/xkcd.md` | partial: `xkcd.com` allows all we use (only `/personal/` disallowed); `imgs.xkcd.com` robots status not determined | 2026-12-22 (cloud, Firecrawl) |
| Sandra and Woo | `source-ledger/sandraandwoo.md` | allowed: robots.txt bars only `ia_archiver`; comic strips CC BY-NC-ND 3.0 | 2026-12-24 (cloud, curl) |
| David Revoy's comics | `source-ledger/revoy.md` | allowed: the thumbnail script and `*/show` are disallowed and not fetched; only CC BY / BY-SA posts | 2026-12-24 (cloud, curl) |
| Arabic Wikisource | `source-ledger/wikisource.md` | allowed: dumps.wikimedia.org/robots.txt 404; export layout and schema NOT verified | 2026-12-22 (cloud, Firecrawl) |
| Wikisource (English) | `source-ledger/wikisource.md` section 10 | allowed: dumps.wikimedia.org/robots.txt 404; export files listed, content NOT verified | 2026-12-23 (cloud, Firecrawl) |
| Arabic Wikiquote | `source-ledger/wikisource.md` section 12 | allowed: dumps.wikimedia.org/robots.txt 404; export NOT listed or verified | 2026-12-23 (offline) |
| Wikiquote (English) | `source-ledger/wikisource.md` section 12 | allowed: dumps.wikimedia.org/robots.txt 404; export NOT listed or verified | 2026-12-23 (offline) |
| Rawiya (راوية) | `source-ledger/rawiya.md` | robots allows all, but terms license display on the site only → not added | 2026-12-20 (cloud, Firecrawl) |
| Open Book Publishers | `source-ledger/obp.md` | blocked: `www.openbookpublishers.com` answers robots.txt with a bot challenge (429); files on `books.openbookpublishers.com`, not read → not added | 2026-12-24 (cloud, curl) |
| Motion Mountain | `source-ledger/motionmountain.md` | robots allows all, but the licence bars use in any product or service without written consent → not added | 2026-12-24 (cloud, curl) |
| Standard Ebooks | `source-ledger/standardebooks.md` | allowed for `*` (only `/honeypot` disallowed); OPDS feeds are members-only by policy, not by robots (O-14) | 2026-12-19 (cloud, WebFetch) |
| Faded Page | `source-ledger/fadedpage.md` | allowed for every path used; `/csearc2.php` disallowed and never requested; EPUB download not verified live | 2026-12-22 (cloud, Firecrawl) |
| Grise Bouille | `source-ledger/grisebouille.md` | allowed: `User-agent: *` with an empty `Disallow:`; live test not run (no DNS in the build sandbox) | 2026-12-23 (cloud, curl) |
| BCcampus Open Textbooks (Pressbooks) | `source-ledger/bccampus.md` | robots allows `*`, but the site and its API answer a Cloudflare challenge (403) → not added | 2026-12-24 (cloud, curl) |
| WHO EMRO e-library | `source-ledger/whoemro.md` | **not built**: `applications.emro.who.int` has no robots.txt (404) and no book listing found there; `www.emro.who.int` not allowed by the network settings, not read | 2026-12-24 (cloud, curl) |
| Getty Publications | `source-ledger/getty.md` | `www.getty.edu` allows the paths read; book files are on `media.getty.edu` (not allowed here, not read) → not added | 2026-12-24 (cloud, curl) |
| Biodiversity Heritage Library | `source-ledger/bhl.md` | blocked: `/oai` and `/data/` allowed, but every page-image, PDF, scan and text path is disallowed for `*` → not added | 2026-12-24 (cloud, curl) |
| MetPublications (the Met) | `source-ledger/metpub.md` | blocked: a bot challenge (HTTP 429) answers every request, robots.txt included → not added | 2026-12-24 (cloud, curl) |
| UNODC E4J comics | `source-ledger/unodc.md` | robots allows `/e4j/`, but every E4J page tried answers 404 → not added | 2026-12-24 (cloud, curl) |
| Mimi & Eunice | `source-ledger/mimieunice.md` | allowed: `User-agent: *` disallows only `/wp-admin/`; CC BY-SA 3.0 | 2026-12-24 (cloud, curl) |
| Give My Regards to Black Jack | `source-ledger/blackjack.md` | allowed: `densho810.com/robots.txt` 404 (no rules); free reuse with title and author credit | 2026-12-24 (cloud, curl) |
| A Celebration of Women Writers | `source-ledger/womenwriters.md` | **removed**: the host answers the app's client with a WAF block page (a refusal, not worked around) | 2026-12-24 (home server) |
| Project Gutenberg Australia | `source-ledger/pgau.md` | allowed: only upload, temp, mail, stats and a cemetery folder disallowed; books public domain in Australia (check other countries) | 2026-12-24 (cloud, curl) |

Phase-2 owner decisions (2026-12-19, delegated to the lead, provisional, the owner may change them; ARCHITECTURE
§15.1): WEBTOON and Tapas = link-out only (access `link`; O-11, O-12); Safahat EPUB only if a cookie-less GET returns
it (O-13); Standard Ebooks = public website, no credentials (O-14). The phase-2 adapters are implemented; WEBTOON and Tapas `read` is not built or not enabled (not advertised) until the owner chooses it.

## Downloads (phase 3)

Each ledger has a section 9 "Downloads (phase 3)" with the policy and its reason (O-16, decided 2026-12-19,
provisional): MangaDex, Gutenberg, 3asq, Safahat (when its book files are on) and Standard Ebooks are allowed;
Noor Book is off until the owner enables it; WEBTOON and Tapas are never downloadable. The local source "My files"
(`local`) has no host class and no ledger: it makes no outbound request.

## Phase-2 home-server session (V-1 … V-6; run on the LAN server, the cloud cannot reach the hosts)

One sitting, in this order. Each step names the ledger section that receives the output. Never raise a budget to pass a
target; a miss is measured (`Server-Timing`, `iostat -x`) and recorded. Owner PIN comes from the terminal or
`ONESHELF_BENCH_PIN`, never from a file. Full command list with the Arabic explanation: README section 8.

| Step | Check | Command (from `backend/`, `ONESHELF_LIVE=1`) | Receives output | Flag decision |
|---|---|---|---|---|
| V-1 | WEBTOON robots (www, m., image hosts), lock field, URL form, age gate | `uv run pytest -m live tests/live/test_live_webtoon.py -s` | webtoon.md 2, 5, 6c | none (level stays the owner's O-11 choice) |
| V-2 | Tapas robots, CDN hosts, four lock flags, mature | `uv run pytest -m live tests/live/test_live_tapas.py -s` | tapas.md 2, 7a | new image host -> lead adds to `TAPAS_HOSTS` |
| V-3 | `downloads.hindawi.org` robots; cookie-less EPUB GET | `test_live_safahat.py`, then `ONESHELF_SAFAHAT_EPUB=1` once | safahat.md 2, 6c | body starts `PK` -> `SAFAHAT_BOOK_FILES_ENABLED = True`; else stay `False` |
| V-5 | Standard Ebooks paging, EPUB link, cookie-less GET returns `PK` | `test_live_standardebooks.py` | standardebooks.md 6b | none (absent `book_file` = external units) |
| V-6 | 3asq latest path allowed by robots (with O-9) | `test_live_arabic_sources.py` | 3asq.md (latest) | row hides itself if disallowed |
| phase-1 leftovers | O-4/O-5 MangaDex, O-6 Gutenberg, O-7/O-10 Noor Book, O-9 3asq | README section 7 | each ledger | as recorded there |

Then the bench (S-1b only after the owner sets `access=read`; safahat only after V-3):

```sh
python scripts/bench_open.py --base http://server:8420 --source tapas --url https://tapas.io/series/534/info
python scripts/bench_open.py --base http://server:8420 --source standardebooks      # then --cached, --cached --cold-ram
python scripts/bench_open.py --base http://server:8420 --source safahat
python scripts/bench_open.py --base http://server:8420 --source standardebooks --search-timing --search-query sherlock
```

Flags are constants in `backend/oneshelf/settings/defaults.py`; flipping one is a reviewed change plus an image rebuild.
After the session: fill the "Verified on" column above, section 7 of each ledger, and tick ROADMAP phase 2.

Offline status (2026-12-19, P2-8): every source has fixture tests and a ledger; the offline S-2/S-3/S-6/S-7/S-8/S-9-repeat
numbers are in each ledger section 7 (`tests/integration/test_phase2_speed.py`); every live number and verdict marked
"pending" in the index is still owed by this session.

"Robots verdict" is one of: `allowed` (every path we use), `partial` (some capability absent, listed in the
ledger), `blocked` (the source cannot be used). "Verified on" is the date the ledger's robots section was
fetched, in ISO form; a ledger older than the robots TTL policy of the owner is re-verified by P6.

## Template (copy into `source-ledger/<source>.md`)

```markdown
# <Source name> ledger

## 1. Identity and hosts
- Source id (adapter id), homepage, operator if known.
- Every host the adapter may contact (API, site, image/CDN, file host), each with its host class.

## 2. robots.txt per path
- For each host: the date fetched, the exact file (quoted or linked to the stored copy under the fixtures),
  the HTTP status and content type received, our User-Agent token matched (`OneShelf`, else `*`).
- A table: path pattern we request -> allowed or disallowed -> capability that needs it.
- Crawl-delay (value or none). A disallowed capability is recorded here as ABSENT, never worked around.

## 3. Limits and budgets
- The source's published rate limits (link, quote, date) and any observed 429/Retry-After behaviour.
- The host-class budgets declared in `settings/defaults.py` (rate, burst, concurrency, per_host) and why each
  is at or below the published limit.

## 4. Required headers
- Headers the source asks clients to send (honest User-Agent, Referer, Accept, X-Requested-With) and the
  ones we deliberately never send (P-10: browser UA, Cookie, Sec-*, client hints).

## 5. Capabilities verified
- For each capability (search, work, catalog, pages, book_file): what was opened, how many bytes/pages/rows,
  the date, and the fixture it produced. Say "not verified" for anything not opened.

## 6. Fixture provenance
- For every file under `backend/tests/fixtures/sources/<source>/`: where it came from (URL and date, or the
  v1 file it was ported from), what was redacted, and the licence/terms if any.

## 7. Live bench numbers
- Filled in by P6 on the home server: S-1/S-1a/S-6/S-7 medians and p95, HDD commit time, with the date.

## 8. Open items
- Owner decisions or checks still pending (ARCHITECTURE section 15 ids), each with who decides.
```
| Open Textbook Library | `source-ledger/opentextlib.md` | allowed (Crawl-delay 120), CC BY 4.0, but a referatory: no book files on open.umn.edu → not added | 2026-12-24 (cloud, curl) |
| NASA e-books | `source-ledger/nasa.md` | allowed: `User-agent: *` / `Allow: /` | 2026-12-24 |
| PositiveNegatives | `source-ledger/positivenegatives.md` | allowed: only `/wp-admin/` disallowed | 2026-12-24 |
| 365tomorrows | `source-ledger/tomorrows.md` | allowed: empty Disallow, Crawl-delay 10; the site redirects every query-string address, so its search and REST API are not used | 2026-12-24 (cloud, curl) |
| Free Novels (Doctorow, Rucker) | `source-ledger/freenovels.md` | allowed: craphound.com allows all; rudyrucker.com disallows only `/kickers`, `/blog/page`; CC per book | 2026-12-24 (cloud, curl) |
| Diesel Sweeties | `source-ledger/dieselsweeties.md` | allowed: robots.txt is empty; CC BY-NC 2.5, only the 2000-2008 strips | 2026-12-24 (cloud, curl) |
| Irregular Webcomic! | `source-ledger/irregular.md` | robots allows `*`, but the home page and strip pages answer a Cloudflare challenge (403); licence not read → not added | 2026-12-24 (cloud, curl) |
| NPS park history books | `source-ledger/npshistory.md` | `www.nps.gov` allows the pages, but the online books were removed; files are on `irma.nps.gov` (not verified) → not added | 2026-12-24 (cloud, curl) |
| SCP Foundation | `source-ledger/scp.md` | allowed: only doubled `/p/` addresses disallowed; CC BY-SA 3.0, text only | 2026-12-24 (cloud, curl) |
| SciDev.Net | `source-ledger/scidev.md` | allowed: only `wp-admin` disallowed; written content CC BY (Arabic 2.0, English 3.0), pictures not taken | 2026-12-24 (cloud, curl) |
| US Government Comics (UNT) | `source-ledger/untcomics.md` | allowed: `User-agent: *` disallows only stats, feedback and `*/zoom/`; Crawl-delay 3; only U.S. government works | 2026-12-24 (cloud, curl) |
| PS Magazine (VCU Scholars Compass) | `source-ledger/psmag.md` | robots allows the paths, but the PDF download answers a Cloudflare challenge (403) → not added | 2026-12-24 (cloud, curl) |
| Duke CSPD comics (Bound by Law?, Theft!) | `source-ledger/boundbylaw.md` | `cspd.law.duke.edu` allows the pages; every comic file is on `law.duke.edu` (not allowed here, not read) → not added | 2026-12-24 (cloud, curl) |
