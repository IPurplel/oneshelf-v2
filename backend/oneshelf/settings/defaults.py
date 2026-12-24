"""Every default value lives here and nowhere else (CLAUDE.md "Conventions").

Host-class budgets double as caps: an adapter that declares more fails at startup (sources.governor.check_caps).
"""

from __future__ import annotations

from ipaddress import IPv4Network, IPv6Network, ip_network

from oneshelf.sources.base import Priority

KiB = 1024
MiB = 1024 * KiB
GiB = 1024 * MiB

MAX_PROFILES = 8  # per person who adds people

# an account per person (ARCHITECTURE 4.6)
USERNAME_MIN = 2
USERNAME_MAX = 30
PASSWORD_MIN = 8
PASSWORD_MAX = 128
PEOPLE_VERIFY_S = (
    1800  # how long after a password a person who is not the owner may manage the people they added
)
# people making their own accounts: on until the owner closes it, and only while accounts are on
SIGN_UP_MAX_ACCOUNTS = 50  # self-made accounts on the server
SIGN_UPS_PER_CLIENT_DAY = 5
SIGN_UP_TRIES_PER_CLIENT_HOUR = 15
SIGN_UP_TRIES_HOUR = 60  # everyone together; each costs one scrypt
OWNER_ONLY_SOURCES = frozenset(
    {"local"}
)  # imported files: never shown to someone the owner lets add people, or to them
SESSION_COOKIE_MAX_AGE_S = 400 * 86400
SESSION_TOUCH_INTERVAL_S = 600  # activity flush period (one background transaction)
SESSION_MEMO_TTL_S = 30  # SessionStore memo; bounds how long another process's change takes to apply

# owner PIN (ARCHITECTURE 4.4). There is NO default PIN anywhere.
PIN_MIN_DIGITS = 4
PIN_MAX_DIGITS = 8
PIN_SCRYPT_LOG2_N = 15
PIN_SCRYPT_R = 8
PIN_SCRYPT_P = 1
PIN_SCRYPT_DKLEN = 32
PIN_SALT_BYTES = 16
PIN_SCRYPT_MAXMEM = 64 * MiB
OWNER_PIN_IDLE_S = 12 * 3600
PIN_MAX_FAILURES_PER_CLIENT = 5
PIN_MAX_FAILURES_PER_PROFILE = 10
PIN_FAILURE_WINDOW_S = 900
PIN_LOCKOUT_S = 300
PIN_LOCKOUT_MAX_S = 3600

# content filter (ARCHITECTURE 4.5)
CONTENT_RATINGS = ("safe", "suggestive", "erotica", "pornographic")
PROFILE_CONTENT_FILTER_DEFAULT: dict[str, list[str]] = {"mangadex": ["safe", "suggestive"]}

TRUSTED_NETWORKS: tuple[IPv4Network | IPv6Network, ...] = tuple(
    ip_network(n)
    for n in (
        "127.0.0.0/8",
        "::1/128",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "fc00::/7",
        "fe80::/10",
    )
)

CATALOG_STALE_AFTER_S = 3600
WORK_LANGUAGES_TTL_S = 3600
CATALOG_INTERACTIVE_PAGES = 2
CATALOG_FULL_REFRESH_S = 7 * 86400
CATALOG_POLL_INTERVAL_MS = 2000
SEARCH_CACHE_TTL_S = 600
SEARCH_CACHE_MAX_ENTRIES = 500

# covers load in the background (ARCHITECTURE 8.4a): a request waits this long, then frees its connection
COVER_WAIT_S = 0.3
COVER_WARM_PER_LISTING = 12  # covers queued as soon as a listing arrives (about what the first screens show)
COVER_WORKERS_PER_SOURCE = 4
COVER_QUEUE_MAX = 300
COVER_TOUCH_BATCH = 20
COVER_FAILURE_TTL_S = 30
LISTED_MEMO_MAX = (
    2000  # listings a work can be opened from at once, without waiting for the source's work page
)
LISTED_MEMO_TTL_S = 3600
ENRICH_RETRY_S = 60  # the work page behind such a work could not be read: try again on a later visit
MULTI_SOURCE_WORKERS = 32  # threads behind the one-connection search / latest streams (they mostly wait)
REQUEST_THREADS = 100  # sync route handlers that may run (mostly: wait) at once; the framework default is 40

# RAM tier (ARCHITECTURE 8.4)
RAM_CACHE_MAX_BYTES = 2 * GiB
RAM_CACHE_MAX_ITEM_BYTES = 16 * MiB
RAM_WARM_ON_START_UNITS = 3
RAM_WARM_MAX_BYTES = 256 * MiB

# disk tier (HDD)
CACHE_PAGES_MAX_BYTES = 20 * GiB
CACHE_DESCRIPTORS_MAX_BYTES = 64 * MiB
CACHE_BOOKS_MAX_BYTES = 10 * GiB
# Books downloaded while the cache disk is away are kept on the data disk up to this size (LRU, then deleted).
BOOK_OFFLINE_MAX_BYTES = 2 * GiB
CACHE_BOOK_HTML_MAX_BYTES = 512 * MiB
CACHE_COVERS_MAX_BYTES = 500 * MiB
CACHE_MIN_AGE_BEFORE_EVICT_S = 600
CACHE_SWEEP_INTERVAL_S = 900
PAGE_MAX_BYTES = 25 * MiB
COVER_PAD_JPEG_QUALITY = 88  # wide covers padded to 2:3 (core/coverpad.py)
COVER_MAX_BYTES = 10 * MiB  # 3asq serves 6400x9188 covers of ~5.9 MB (measured 2026-12-23)
# A cover over this size is stored as a JPEG that fills COVER_DISPLAY_PX. The widest cover on screen is 280 CSS px
# (the desktop work column), so 640 covers a 2x screen, and phones at 3x (112-180 px).
COVER_SHRINK_OVER_BYTES = 200 * KiB
COVER_DISPLAY_PX = (640, 960)
COVER_JPEG_QUALITY = 82
# Long webtoon strips are one tall image per page: 3asq serves 1080 x 34_000-63_500 (37-69 MP)
# (measured 2026-12-22). 65_535 is the JPEG format's own side limit; 80 MP keeps the bomb cap.
IMAGE_MAX_PIXELS = 80_000_000
IMAGE_MAX_SIDE = 65_535

# reader speed (ARCHITECTURE 8.2, 8.6)
READER_FETCH_WORKERS = 8
READER_NEAR_PAGES = 3
NEXT_UNIT_WARM_PAGES = 3
CONTEXT_WARM_PAGES = 2
PREFETCH_TASK_TTL_S = 120
PREFETCH_QUEUE_MAX = 300
PAGE_UNIT_MEMO_TTL_S = 300
PAGE_GONE_TTL_S = 600  # a page image the source has removed is not asked for again this long
VERIFY_PER_S = 4
READER_CLIENT_PRELOAD_AHEAD = 3
READER_CLIENT_PRELOAD_BEHIND = 1
READER_CLIENT_MAX_INFLIGHT = 3
SANITIZER_VERSION = 3  # 2: self-closed XHTML tags no longer blank a chapter; 3: SVG pictures served as PNG
EPUB_OPEN_HANDLES = 4
TARGET_FIRST_PAGE_COLD_S = 2.0
TARGET_CACHED_OPEN_MS = 150
TARGET_DISK_OPEN_MS = 400
TARGET_FIRST_PAGE_COLD_3ASQ_S = 2.5
TARGET_PDF_DISK_OPEN_MS = 400
TARGET_PDF_RAM_OPEN_MS = 150
TARGET_PDF_RENDER_OVERHEAD_S = 1.0
BOOK_MAX_BYTES = 200 * MiB
EPUB_MAX_ENTRIES = 10_000
EPUB_MAX_UNCOMPRESSED = 1 * GiB
EPUB_MAX_RATIO = 100

# PDF (ARCHITECTURE 8.3a)
PDF_MAX_BYTES = 512 * MiB  # Black Jack volumes reach 478 MiB
PDF_MAX_PAGES = 3000
PDF_RENDER_WORKERS = 2  # ONESHELF_PDF_RENDER_WORKERS overrides
PDF_RENDER_WIDTH = 1600
PDF_MAX_HEIGHT_PX = 4800
PDF_JPEG_QUALITY = 82
PDF_AHEAD_PAGES = 10
PDF_PAGE_TIMEOUT_S = 20
PDF_WORKER_MEM_BYTES = 1 * GiB
PDF_WORKER_CPU_S = 60
PDF_RENDERER_VERSION = 1

READ_THRESHOLD = 0.97
CONTINUE_LIMIT = 20

HTTP_CONNECT_TIMEOUT_S = 10
HTTP_READ_TIMEOUT_S = 30
HTTP_MAX_REDIRECTS = 5
HTTP_MAX_JSON_BYTES = 10 * MiB
HTTP_RETRY_ATTEMPTS = 3
HTTP_KEEPALIVE_EXPIRY_S = 90
DNS_CHECK_TTL_S = 60
HTTP2_ENABLED = True  # kill switch: False -> HTTP/1.1 keep-alive only

GOVERNOR_MAX_WAIT_S: dict[Priority, float] = {
    Priority.VIEW: 20,
    Priority.NEAR: 30,
    Priority.INTERACTIVE: 15,
    Priority.AHEAD: 120,
    Priority.PREFETCH: 120,
    Priority.BACKGROUND: 300,
}
ROBOTS_TTL_S = 86400
ROBOTS_FAILURE_RETRY_S = 3600  # robots.txt refused (401/403/429/other 4xx) or not a text/plain body
# robots.txt could not be read at all (network or DNS failure, 5xx): try again sooner; nothing is fetched meanwhile
ROBOTS_UNREACHABLE_RETRY_S = 300
USER_AGENT = "OneShelf/2.0 (self-hosted personal reader; +https://github.com/IPurplel/oneshelf-v2)"
# The only exceptions to "never fetch a path robots.txt disallows", approved by the owner on 2026-12-22 (decision
# card "Approve the MangaDex reading exception in OneShelf's code?"). MangaDex's own API docs tell reader apps to
# call /at-home/server/{chapter} for page links (40/min) and to report every volunteer-node image load, while
# api.mangadex.org/robots.txt disallows /at-home/ for crawlers. URL prefixes; an unreadable robots.txt still blocks.
ROBOTS_OWNER_EXCEPTIONS: tuple[str, ...] = (
    "https://api.mangadex.org/at-home/server/",
    "https://api.mangadex.network/report",
    # Owner, 2026-12-23 (decision card "Allow arXiv's official search API as a robots exception?"): arXiv's
    # documented API for apps; export.arxiv.org/robots.txt says "Disallow: /" for all. Used at 1 request per 3 s.
    "https://export.arxiv.org/api/query?",
)
ROBOTS_UA_TOKEN = "OneShelf"  # noqa: S105  (a robots.txt user-agent token, not a secret)

# Host-class budgets (ARCHITECTURE 7.3). Each is also the CAP for its adapter.
MANGADEX_CLASSES: dict[str, dict[str, object]] = {
    "api": {"rate_per_s": 4.0, "burst": 4, "concurrency": 3},
    "athome": {"rate_per_s": 40 / 60, "burst": 3, "concurrency": 2},
    "nodes": {"rate_per_s": 8.0, "burst": 8, "concurrency": 4, "per_host": True},
    "uploads": {"rate_per_s": 8.0, "burst": 8, "concurrency": 4},
    "report": {"rate_per_s": 2.0, "burst": 2, "concurrency": 1, "min_priority": Priority.BACKGROUND},
}
MANGADEX_FEED_PAGE = 500
ATHOME_BASEURL_TTL_S = 600
ATHOME_REPORT_QUEUE_MAX = 200
BOOK_REF_TTL_S = 600  # a source's FileRef (download link) is reused by classify and the download job

GUTENBERG_CLASSES: dict[str, dict[str, object]] = {
    "gutenberg": {
        "rate_per_s": 0.5,
        "burst": 1,
        "concurrency": 2,
    },  # 2: one slot stays free for VIEW/INTERACTIVE
}
GUTENBERG_CATALOG_MAX_AGE_S = 7 * 86400

THREEASQ_HOSTS = ("3asq.online",)
THREEASQ_CLASSES: dict[str, dict[str, object]] = {
    "site": {
        "rate_per_s": 1 / 3,
        "burst": 3,
        "concurrency": 2,
        "exclude_prefixes": ("/wp-content/uploads/",),
    },
    "uploads": {"rate_per_s": 2.0, "burst": 4, "concurrency": 2, "path_prefix": "/wp-content/uploads/"},
}
THREEASQ_CHAPTERS_PER_PAGE = 50
THREEASQ_MAX_LIST_PAGES = 100

NOORBOOK_HOSTS = ("www.noor-book.com",)
NOORBOOK_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.5, "burst": 2, "concurrency": 2, "exclude_prefixes": ("/publice/",)},
    "covers": {"rate_per_s": 2.0, "burst": 4, "concurrency": 2, "path_prefix": "/publice/"},
    "files": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1},
}
FAKE_CLASSES: dict[str, dict[str, object]] = {
    "fake": {"rate_per_s": 1000.0, "burst": 1000, "concurrency": 2},
}

# ---- phase 2 sources (docs/plan/phase-2.md 4.1; ledgers docs/source-ledger/*.md). All figures are caps. ----
# WEBTOON (access: owner decision O-11, decided 2026-12-19, provisional: link only; V-1). Image hosts are exact,
# not *.pstatic.net: an image elsewhere fails with forbidden_host for that page and the lead adds the host.
WEBTOON_HOSTS = (
    "www.webtoons.com",
    "m.webtoons.com",
    "webtoon-phinf.pstatic.net",
    "swebtoon-phinf.pstatic.net",
)
WEBTOON_CLASSES: dict[str, dict[str, object]] = {
    "site": {"hosts": ("www.webtoons.com",), "rate_per_s": 1 / 3, "burst": 2, "concurrency": 2},
    "api": {
        "hosts": ("m.webtoons.com",),
        "path_prefix": "/api/",
        "rate_per_s": 0.5,
        "burst": 2,
        "concurrency": 1,
    },
    "m-site": {  # catch-all for m.webtoons.com outside /api/ (robots.txt, redirect hops)
        "hosts": ("m.webtoons.com",),
        "exclude_prefixes": ("/api/",),
        "rate_per_s": 1 / 3,
        "burst": 2,
        "concurrency": 1,
    },
    "images": {
        "hosts": ("webtoon-phinf.pstatic.net", "swebtoon-phinf.pstatic.net"),
        "rate_per_s": 2.0,
        "burst": 4,
        "concurrency": 2,
    },
}
WEBTOON_EPISODES_PAGE = 30
TAPAS_TOKEN_MARGIN_S = 30  # a signed image URL is re-read from the episode page this long before it expires
COVERS_INTERACTIVE_FIRST = (
    6  # of one results page only this many covers are fetched at INTERACTIVE; rest PREFETCH
)
WEBTOON_MAX_LIST_PAGES = 60
WEBTOON_LANGS = ("en", "fr", "es", "de", "id", "th", "zh-hant")  # first path segment of a series URL

# Tapas (access: O-12, decided 2026-12-19, provisional: link only; V-2)
TAPAS_HOSTS = ("tapas.io", "us-a.tapas.io")
TAPAS_CLASSES: dict[str, dict[str, object]] = {
    "site": {"hosts": ("tapas.io",), "rate_per_s": 1 / 3, "burst": 2, "concurrency": 2},
    "images": {"hosts": ("us-a.tapas.io",), "rate_per_s": 2.0, "burst": 4, "concurrency": 2},
}
TAPAS_EPISODES_PAGE = 20
TAPAS_MAX_LIST_PAGES = 200

# Safahat / Hindawi (book file: O-13 + V-3)
SAFAHAT_HOSTS = ("www.safahat.org", "downloads.hindawi.org")
SAFAHAT_CLASSES: dict[str, dict[str, object]] = {
    "site": {"hosts": ("www.safahat.org",), "rate_per_s": 0.5, "burst": 2, "concurrency": 2},
    "covers": {
        "hosts": ("downloads.hindawi.org",),
        "path_prefix": "/covers/",
        "rate_per_s": 2.0,
        "burst": 4,
        "concurrency": 2,
    },
    "files": {
        "hosts": ("downloads.hindawi.org",),
        "path_prefix": "/books/",
        "rate_per_s": 0.2,
        "burst": 1,
        "concurrency": 1,
    },
    "files-other": {  # catch-all for downloads.hindawi.org outside /covers/ and /books/ (robots.txt, redirects)
        "hosts": ("downloads.hindawi.org",),
        "exclude_prefixes": ("/covers/", "/books/"),
        "rate_per_s": 0.2,
        "burst": 1,
        "concurrency": 1,
    },
}
SAFAHAT_BOOK_FILES_ENABLED = (
    False  # the lead sets True only after V-3 shows a cookie-less GET returns the EPUB (O-13)
)

# arXiv (ToU: <= 1 request / 3 s, one connection; arxiv.org Crawl-delay 15; O-15 + V-4)
ARXIV_HOSTS = ("export.arxiv.org", "arxiv.org")
ARXIV_CLASSES: dict[str, dict[str, object]] = {
    "api": {"hosts": ("export.arxiv.org",), "rate_per_s": 1 / 3, "burst": 1, "concurrency": 1},
    "site": {"hosts": ("arxiv.org",), "rate_per_s": 1 / 15, "burst": 1, "concurrency": 1},
}
ARXIV_SEARCH_PAGE = 20
ARXIV_MAX_PAGE = 10
ARXIV_REDUCED = False  # the lead sets True only if V-4 finds export.arxiv.org /api disallowed (O-15)
ARXIV_LATEST_DAYS = 7  # latest = papers submitted in the last N days (UTC), newest first; absent when reduced

# Standard Ebooks (public website, no credentials: O-14; V-5)
# Books come from the CC0 source repositories on GitHub (codeload.github.com: no robots.txt, checked 2026-12-23);
# the site's .epub link answers anonymous clients with a donation page.
STANDARDEBOOKS_HOSTS = ("standardebooks.org", "codeload.github.com")
STANDARDEBOOKS_CLASSES: dict[str, dict[str, object]] = {
    "site": {
        "hosts": ("standardebooks.org",),
        "rate_per_s": 0.5,
        "burst": 2,
        "concurrency": 2,
        "exclude_prefixes": ("/images/",),
    },
    "images": {
        "hosts": ("standardebooks.org",),
        "path_prefix": "/images/",
        "rate_per_s": 2.0,
        "burst": 4,
        "concurrency": 2,
    },
    "source": {"hosts": ("codeload.github.com",), "rate_per_s": 0.2, "burst": 2, "concurrency": 1},
}
STANDARDEBOOKS_SEARCH_PER_PAGE = 24

# ---- phase 2b sources (docs/plan/phase-2b.md; ledgers docs/source-ledger/{archive,openiti,aco}.md). Caps. ----
# Internet Archive: public advancedsearch + metadata + download APIs (robots: only /control/ and /report/
# disallowed, 2026-12-20). No published numeric limit, so budgets are conservative. Downloads redirect from
# archive.org/download/ to a data node (ia*.us.archive.org), which has its own robots.txt (checked at runtime).
ARCHIVE_HOSTS = ("archive.org", "*.us.archive.org", "*.ca.archive.org", "*.eu.archive.org")  # data nodes
ARCHIVE_CLASSES: dict[str, dict[str, object]] = {
    "api": {
        "hosts": ("archive.org",),
        "exclude_prefixes": ("/download/", "/services/img/"),
        "rate_per_s": 1.0,
        "burst": 2,
        "concurrency": 2,
    },
    "covers": {
        "hosts": ("archive.org",),
        "path_prefix": "/services/img/",
        "rate_per_s": 2.0,
        "burst": 4,
        "concurrency": 2,
    },
    "download": {
        "hosts": ("archive.org",),
        "path_prefix": "/download/",
        "rate_per_s": 0.5,
        "burst": 1,
        "concurrency": 1,
    },
    "files": {
        "hosts": ("*.us.archive.org", "*.ca.archive.org", "*.eu.archive.org"),
        "rate_per_s": 0.5,
        "burst": 1,
        "concurrency": 1,
    },
}
ARCHIVE_SEARCH_ROWS = 24
ARCHIVE_MAX_PAGE = 40
# Only items whose uploader declared an open licence or the public-domain mark are listed (owner rule: legal
# sources only). Lending-library collections are always excluded.
ARCHIVE_LICENSE_PATTERNS = ("creativecommons.org", "publicdomain")
ARCHIVE_EXCLUDED_COLLECTIONS = ("inlibrary", "printdisabled", "lendinglibrary", "internetarchivebooks")
ARCHIVE_LANGUAGES = {"ar": "ara", "en": "eng"}  # profile content language -> IA MARC language code
ARCHIVE_LATEST_LANGUAGES = (
    "ara",
)  # the latest list is Arabic (owner: Arabic first; the mixed list was all English)
# /services/img/ answers the Archive's logo for items without a thumbnail (live 2026-12-23: 320x220, 3777 bytes)
ARCHIVE_PLACEHOLDER_SIZE = (320, 220)
ARCHIVE_PLACEHOLDER_MAX_BYTES = 6_000
# Title patterns left out of the latest list in the query itself: Gallica manuscript scans (manu2-…) titled only
# with their id (live 2026-12-23: 17 of the 20 newest Arabic items), so pages are not left nearly empty.
ARCHIVE_LATEST_EXCLUDE_TITLES = ("btv1b*",)
ARCHIVE_LATEST_SORT = "publicdate desc"  # advancedsearch sort[] for the latest list (newest public first)

# OpenITI (Open Islamicate Texts Initiative): premodern Arabic texts in OpenITI mARkdown, served from GitHub's
# raw host (robots.txt answers 404 = allow all, 2026-12-20). The adapter keeps a local search index of the
# release metadata (like Gutenberg) and turns a text into an EPUB on the server.
OPENITI_HOSTS = ("raw.githubusercontent.com",)
OPENITI_CLASSES: dict[str, dict[str, object]] = {
    "raw": {"rate_per_s": 0.5, "burst": 2, "concurrency": 2},
}
OPENITI_CATALOG_MAX_AGE_S = 30 * 86400
# Pinned release (a git tag on OpenITI/RELEASE, so URLs never move under an existing index). Bump both together
# when a new release is adopted; record it in docs/source-ledger/openiti.md.
OPENITI_RELEASE_REF = "v2025.1.9"
OPENITI_METADATA_FILE = "metadata/OpenITI_metadata_2025-1-9.tsv"
OPENITI_EPUB_MAX_PARA_CHARS = 20_000  # one paragraph longer than this is split at whitespace (bounded XHTML)
OPENITI_TEXT_MAX_BYTES = 64 * MiB

# Arabic Collections Online (NYU and partners): public-domain Arabic books, search HTML on aco.dlib.nyu.edu,
# per-book low-resolution PDF on mc.dlib.nyu.edu, read through the sandboxed PDF worker.
ACO_HOSTS = ("aco.dlib.nyu.edu", "mc.dlib.nyu.edu")
ACO_CLASSES: dict[str, dict[str, object]] = {
    "site": {"hosts": ("aco.dlib.nyu.edu",), "rate_per_s": 0.5, "burst": 2, "concurrency": 2},
    "files": {"hosts": ("mc.dlib.nyu.edu",), "rate_per_s": 0.2, "burst": 1, "concurrency": 1},
}

# ---- phase 2c sources (docs/plan/phase-2c.md). Each block is owned by its package. Caps. ----
# >>> P2c-1 peppercarrot
PEPPERCARROT_HOSTS = ("www.peppercarrot.com",)  # pages, listing and images all live on this one host
# No published rate limit and no robots Crawl-delay (ledger peppercarrot.md); budgets are our own modest choice.
PEPPERCARROT_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.5, "burst": 2, "concurrency": 2, "exclude_prefixes": ("/0_sources/",)},
    "images": {"rate_per_s": 1.0, "burst": 3, "concurrency": 2, "path_prefix": "/0_sources/"},
}
# Translation tracks offered (site language codes; the low-res file names are prefixed with the same code).
PEPPERCARROT_LANGS = ("ar", "en")
# <<< P2c-1 peppercarrot
# <<< P2c-1 peppercarrot

# ---- phase 2d sources (docs/plan/phase-2d.md). Each block is owned by its package. Caps. ----
# >>> P2d-1 wikisource
# Arabic Wikisource: public-domain Arabic texts from the monthly MediaWiki content export on dumps.wikimedia.org
# (CC BY-SA 4.0). The live /w/ API stays off (robots). The adapter downloads the export, keeps a local index and
# builds an EPUB per text on the server.
WIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
WIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1},
}
WIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikisource/"
WIKISOURCE_MIN_FREE_BYTES = 2 * GiB  # free disk needed before downloading and before staging
WIKISOURCE_EXPORT_MAX_BYTES = 1 * GiB  # one compressed part; the whole export was 275 MB (2026-12)
WIKISOURCE_XML_MAX_BYTES = 8 * GiB  # decompressed, per part (bomb limit)
WIKISOURCE_XML_HEADER_MAX_BYTES = 4 * MiB  # before the first page (all wikis); read again on a resume
WIKISOURCE_CATALOG_MAX_AGE_S = 30 * 24 * 3600
WIKISOURCE_FAILURE_RETRY_S = 600  # after a failed build with nothing to answer from
# after a failed refresh of an existing index, or a bad export (which is itself not fetched again for MAX_AGE)
WIKISOURCE_STALE_RETRY_S = 6 * 3600
WIKISOURCE_BOOK_MAX_SECTIONS = 2000  # pages of one work in one EPUB (also held under BOOK_MAX_BYTES)
WIKISOURCE_BOOK_MAX_TEXT_BYTES = 3 * BOOK_MAX_BYTES  # raw wikitext read into memory for one EPUB
# ProofreadPage: <pages index=... /> is replaced by the text of the scanned pages (Page namespace)
WIKISOURCE_TAG_MAX_PAGES = 1500  # one tag
WIKISOURCE_TRANSCLUDE_MAX_PAGES = 3000  # all tags of one wiki page
WIKISOURCE_EXPANDED_MAX_BYTES = 16 * MiB  # one wiki page after transclusion
# all transcluded pages of one build together (the index stores a copy of the text for every page that uses it)
WIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 4 * GiB
# A work with less text than this (headings and link lists aside) is not listed in search, unless at least half of
# its text is verse lines (a short poem). It still opens by its key; only a work with no text at all does not.
WIKISOURCE_MIN_TEXT_CHARS = 100
# a build commits its checkpoint every this many pages, and logs its step and time left every this often
WIKISOURCE_BUILD_COMMIT_PAGES = 10_000
WIKISOURCE_BUILD_LOG_S = 600
# A latest list (Discover) may start a wiki's first index build only in these languages; others wait for a search
WIKI_LATEST_BUILD_LANGUAGES = ("ar", "en")
# a finished index copied from the cache disk to the data disk is flushed in steps of this size (build_io)
BUILD_COPY_SYNC_BYTES = 8 * MiB
BUILD_KEEP_FREE_BYTES = 1 * GiB  # left free on the data disk by that copy
# <<< P2d-1 wikisource
# >>> P2d-2 oapen
# OAPEN: open-access academic books (PDF, licence per book). Metadata via OAI-PMH /oai/request, files via
# /bitstream/. robots Crawl-delay 10 (2026-12-22), so the metadata is harvested into a local index. The site also
# limits each address per day (its 429 page: "Daily request limit is 1000"), so the harvest keeps well below that
# and leaves the rest for reading.
OAPEN_HOSTS = ("library.oapen.org",)
OAPEN_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.1, "burst": 1, "concurrency": 1},
}
OAPEN_OAI_SET = "com_20.500.12657_5"  # "Books" (chapters are a separate community and are not listed)
OAPEN_HIDDEN_SETS = ("com_20.500.12657_45647", "col_20.500.12657_45648")  # "Dark archive"
OAPEN_OAI_MAX_BYTES = 16 * MiB  # one ListRecords page of 100 records is about 1 MiB
OAPEN_CATALOG_MAX_AGE_S = 30 * 86400
OAPEN_DAILY_HARVEST_REQUESTS = 700  # ~52,000 books / 100 per page = ~520 pages
OAPEN_RETRY_S = 60.0
OAPEN_MAX_FAILURES = 8
OAPEN_FAILURE_RETRY_S = 600.0
OAPEN_DESCRIPTION_MAX_CHARS = 1000
OAPEN_PAGE_SIZE = 20
OAPEN_DAILY_REQUEST_LIMIT = 1000  # the site's own, per address
OAPEN_DAILY_READING_RESERVE = 200  # the harvest and covers stop this far below it
OAPEN_DAILY_COVER_FETCHES = 50  # each is two requests (the link redirects)
# <<< P2d-2 oapen
# >>> P2d-4 fadedpage
# Faded Page: DRM-free EPUBs of books public domain in Canada (life+50 at publication time, like Saudi law).
# The full list is HTML (allbooks.php); /csearc2.php is disallowed, so search runs over a local index.
FADEDPAGE_HOSTS = ("www.fadedpage.com",)
FADEDPAGE_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.5, "burst": 2, "concurrency": 1},
}
FADEDPAGE_CATALOG_MAX_AGE_S = 7 * 24 * 3600  # rebuild the local book list at most weekly
FADEDPAGE_CATALOG_RETRY_S = 300  # after a failed build, wait this long before another walk of the list
FADEDPAGE_CATALOG_MAX_BOOKS = 100_000  # a list claiming more is not the list we know
FADEDPAGE_SEARCH_PAGE_SIZE = 20
FADEDPAGE_CATALOG_MAX_PAGES = 1000  # requests per walk (the site shows 250 rows a page)
FADEDPAGE_COVER_MISSING_TTL_S = 24 * 3600  # a book without cover.jpg is not asked again for this long
FADEDPAGE_COVER_MISSING_MAX = 1000  # remembered misses
FADEDPAGE_CATALOG_MIN_COVERAGE = 0.95  # of the claimed total; a walk that collects fewer books fails
# <<< P2d-4 fadedpage
# >>> P2d-5 xkcd
# xkcd: webcomic, CC BY-NC 2.5; the site invites automated use of its JSON interface (/info.0.json).
XKCD_HOSTS = ("xkcd.com", "imgs.xkcd.com")
XKCD_CLASSES: dict[str, dict[str, object]] = {
    "api": {"hosts": ("xkcd.com",), "rate_per_s": 1.0, "burst": 3, "concurrency": 2},
    "images": {"hosts": ("imgs.xkcd.com",), "rate_per_s": 1.0, "burst": 3, "concurrency": 2},
}
XKCD_INDEX_TTL_S = 6 * 3600  # how long the /archive/ strip list is reused (xkcd posts three times a week)
XKCD_VOLUME_SIZE = 100  # strips per unit
# Strips with no static image: 404 does not exist; 1608 and 1663 are interactive ("img" names no file).
# Any other such strip is refused when its page is fetched.
XKCD_NO_IMAGE_STRIPS = frozenset({404, 1608, 1663})
XKCD_COVER_URL = "https://imgs.xkcd.com/comics/barrel_cropped_(1).jpg"  # strip 1
# <<< P2d-5 xkcd

# ---- phase 2e sources (docs/plan/phase-2e.md). Each block is owned by its package. Caps. ----
# >>> P2e-1 openstax
# OpenStax: CC-licensed textbooks; catalogue JSON on openstax.org/apps/cms/api, PDFs on assets.openstax.org
# (its robots.txt answers 403 = no rules published, RFC 9309 2.3.1.3, as robots.py now treats it).
# SVG covers (OpenStax) are rasterised in a limited one-shot process (core/svg_raster.py); only PNG leaves it.
SVG_MAX_BYTES = 2 * MiB
SVG_RASTER_WIDTH = 640
SVG_RASTER_MAX_WIDTH = 2_000
SVG_RASTER_TIMEOUT_S = 15.0
SVG_WORKER_MEM_BYTES = 512 * MiB
SVG_WORKER_CPU_S = 10
OPENSTAX_CATALOG_TTL_S = 24 * 3600  # the whole catalogue (~130 pages, ~1 MiB) kept in memory
OPENSTAX_HOSTS = ("openstax.org", "assets.openstax.org")
OPENSTAX_CLASSES: dict[str, dict[str, object]] = {
    "site": {"hosts": ("openstax.org",), "rate_per_s": 0.5, "burst": 2, "concurrency": 1},
    # assets.openstax.org is a CDN; no published limit. 1 req/s burst 4 lets the ~70 small SVG covers load in
    # seconds; PDFs stay one at a time (concurrency 1).
    "files": {"hosts": ("assets.openstax.org",), "rate_per_s": 1.0, "burst": 4, "concurrency": 1},
}
# <<< P2e-1 openstax
# >>> P2e-2 dadd
# DADD Initiative (حكايات ض): Arabic illustrated children's stories, CC licence per story. Catalogue in the static
# data files /assets/js/stories{1,2}-data.js; PDFs and covers on an Azure blob host (robots 401 = no rules).
DADD_CATALOG_TTL_S = 86_400  # the two data files are static; kept in memory, re-read at most daily
DADD_SEARCH_PAGE_SIZE = 20
# Licences listed (a story with any other value is left out). Collection 2 has no per-story field: its page says
# every story is CC BY-SA 4.0.
DADD_LICENSES = ("CC BY-SA 4.0", "CC BY-NC-SA 4.0")
DADD_COLLECTION2_LICENSE = "CC BY-SA 4.0"
DADD_HOSTS = ("dadd-initiative.org", "daddwebmedia.blob.core.windows.net")
DADD_CLASSES: dict[str, dict[str, object]] = {
    "site": {"hosts": ("dadd-initiative.org",), "rate_per_s": 0.5, "burst": 2, "concurrency": 1},
    "files": {
        "hosts": ("daddwebmedia.blob.core.windows.net",),
        "rate_per_s": 0.5,
        "burst": 1,
        "concurrency": 1,
    },
}
# <<< P2e-2 dadd
# >>> P2f-1 enwikisource
# Wikisource (English): CC BY-SA 4.0, the shared wiki adapter (sources/wikisource/). The 2026-12-01 export is two
# files of 3,339,225,450 and 197,000,756 bytes. A limit not set here is Arabic Wikisource's (WIKISOURCE_*).
ENWIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
ENWIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ENWIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/enwikisource/"
# whole build (held counts): export, staging, new index; measured peak 20.9 GB (2026-12-23)
ENWIKISOURCE_MIN_FREE_BYTES = 24 * GiB
ENWIKISOURCE_EXPORT_MAX_BYTES = 5 * GiB  # one compressed part
ENWIKISOURCE_XML_MAX_BYTES = 64 * GiB  # decompressed, per part (bomb limit)
ENWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 24 * GiB  # transcluded copies over one build
ENWIKISOURCE_INDEX_MAX_BYTES = 12 * GiB  # compressed text kept in the index; later works are left out
# <<< P2f-1 enwikisource
# >>> P2f-2 arwikibooks
# ويكي الكتب · Arabic Wikibooks: CC BY-SA 4.0, the shared wiki adapter. The 2026-12-01 export is 8,759,904 bytes.
ARWIKIBOOKS_HOSTS = ("dumps.wikimedia.org",)
ARWIKIBOOKS_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ARWIKIBOOKS_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikibooks/"
ARWIKIBOOKS_MIN_FREE_BYTES = 1 * GiB
ARWIKIBOOKS_EXPORT_MAX_BYTES = 256 * MiB
ARWIKIBOOKS_XML_MAX_BYTES = 2 * GiB
# <<< P2f-2 arwikibooks
# >>> P2f-3 enwikibooks
# Wikibooks (English): CC BY-SA 4.0, the shared wiki adapter. The 2026-12-01 export is 261,448,999 bytes.
ENWIKIBOOKS_HOSTS = ("dumps.wikimedia.org",)
ENWIKIBOOKS_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ENWIKIBOOKS_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/enwikibooks/"
ENWIKIBOOKS_MIN_FREE_BYTES = 4 * GiB
ENWIKIBOOKS_EXPORT_MAX_BYTES = 1 * GiB
ENWIKIBOOKS_XML_MAX_BYTES = 8 * GiB
# <<< P2f-3 enwikibooks
# >>> P2h-1 arwikiquote
# ويكي الاقتباس · Arabic Wikiquote: CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): 14.2 MB.
ARWIKIQUOTE_HOSTS = ("dumps.wikimedia.org",)
ARWIKIQUOTE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ARWIKIQUOTE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikiquote/"
ARWIKIQUOTE_MIN_FREE_BYTES = 512 * MiB
ARWIKIQUOTE_EXPORT_MAX_BYTES = 128 * MiB
ARWIKIQUOTE_XML_MAX_BYTES = 1 * GiB
# <<< P2h-1 arwikiquote
# >>> P2h-2 enwikiquote
# Wikiquote (English): CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): not looked up; assumed near 200 MB.
ENWIKIQUOTE_HOSTS = ("dumps.wikimedia.org",)
ENWIKIQUOTE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ENWIKIQUOTE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/enwikiquote/"
ENWIKIQUOTE_MIN_FREE_BYTES = 3 * GiB
ENWIKIQUOTE_EXPORT_MAX_BYTES = 1 * GiB
ENWIKIQUOTE_XML_MAX_BYTES = 6 * GiB
# <<< P2h-2 enwikiquote
# >>> P2i-12 wikiversity
# ويكي الجامعة · Arabic Wikiversity: CC BY-SA 4.0, the shared wiki adapter. The 2026-12-01 export is 6,054,569 bytes.
ARWIKIVERSITY_HOSTS = ("dumps.wikimedia.org",)
ARWIKIVERSITY_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ARWIKIVERSITY_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/arwikiversity/"
ARWIKIVERSITY_MIN_FREE_BYTES = 512 * MiB
ARWIKIVERSITY_EXPORT_MAX_BYTES = 128 * MiB
ARWIKIVERSITY_XML_MAX_BYTES = 1 * GiB
# Wikiversity (English): CC BY-SA 4.0, the shared wiki adapter. The 2026-12-01 export is 196,392,341 bytes.
ENWIKIVERSITY_HOSTS = ("dumps.wikimedia.org",)
ENWIKIVERSITY_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ENWIKIVERSITY_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/enwikiversity/"
ENWIKIVERSITY_MIN_FREE_BYTES = 3 * GiB
ENWIKIVERSITY_EXPORT_MAX_BYTES = 1 * GiB
ENWIKIVERSITY_XML_MAX_BYTES = 8 * GiB
# <<< P2i-12 wikiversity
# >>> P2h-3 eswikisource
# Wikisource (Español): CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): 262 MB.
ESWIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
ESWIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ESWIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/eswikisource/"
ESWIKISOURCE_MIN_FREE_BYTES = 4 * GiB
ESWIKISOURCE_EXPORT_MAX_BYTES = 1 * GiB
ESWIKISOURCE_XML_MAX_BYTES = 8 * GiB
ESWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 4 * GiB
# <<< P2h-3 eswikisource
# >>> P2h-4 dewikisource
# Wikisource (Deutsch): CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): 615 MB.
DEWIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
DEWIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
DEWIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/dewikisource/"
DEWIKISOURCE_MIN_FREE_BYTES = 8 * GiB
DEWIKISOURCE_EXPORT_MAX_BYTES = 2 * GiB
DEWIKISOURCE_XML_MAX_BYTES = 16 * GiB
DEWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 8 * GiB
# <<< P2h-4 dewikisource
# >>> P2h-5 itwikisource
# Wikisource (Italiano): CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): 464 MB.
ITWIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
ITWIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
ITWIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/itwikisource/"
ITWIKISOURCE_MIN_FREE_BYTES = 6 * GiB
ITWIKISOURCE_EXPORT_MAX_BYTES = 2 * GiB
ITWIKISOURCE_XML_MAX_BYTES = 12 * GiB
ITWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 6 * GiB
# <<< P2h-5 itwikisource
# >>> P2h-6 fawikisource
# ویکی‌نبشته · Persian Wikisource: CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): 49 MB.
FAWIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
FAWIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
FAWIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/fawikisource/"
FAWIKISOURCE_MIN_FREE_BYTES = 1 * GiB
FAWIKISOURCE_EXPORT_MAX_BYTES = 256 * MiB
FAWIKISOURCE_XML_MAX_BYTES = 2 * GiB
FAWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 1 * GiB
# <<< P2h-6 fawikisource
# >>> P2h-7 trwikisource
# Wikisource (Türkçe): CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): 27 MB.
TRWIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
TRWIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
TRWIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/trwikisource/"
TRWIKISOURCE_MIN_FREE_BYTES = 768 * MiB
TRWIKISOURCE_EXPORT_MAX_BYTES = 128 * MiB
TRWIKISOURCE_XML_MAX_BYTES = 1 * GiB
TRWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 512 * MiB
# <<< P2h-7 trwikisource
# >>> P2h-8 urwikisource
# ویکی ماخذ · Urdu Wikisource: CC BY-SA 4.0, the shared wiki adapter. Compressed export (2026-12): 11 MB.
URWIKISOURCE_HOSTS = ("dumps.wikimedia.org",)
URWIKISOURCE_CLASSES: dict[str, dict[str, object]] = {
    "dumps": {"rate_per_s": 0.2, "burst": 1, "concurrency": 1}
}
URWIKISOURCE_EXPORT_URL = "https://dumps.wikimedia.org/other/mediawiki_content_current/urwikisource/"
URWIKISOURCE_MIN_FREE_BYTES = 512 * MiB
URWIKISOURCE_EXPORT_MAX_BYTES = 64 * MiB
URWIKISOURCE_XML_MAX_BYTES = 512 * MiB
URWIKISOURCE_EXPANDED_TOTAL_MAX_BYTES = 256 * MiB
# <<< P2h-8 urwikisource
# >>> P2f-5 storybooks
# قصص Global Storybooks: CC BY / BY-NC per story, read from the project's public repositories. No rate limit is
# published for raw.githubusercontent.com; a book is one page plus about a dozen 30 KB pictures, so the burst
# covers one book. See docs/source-ledger/storybooks.md.
STORYBOOKS_HOSTS = ("raw.githubusercontent.com",)
STORYBOOKS_CLASSES: dict[str, dict[str, object]] = {"site": {"rate_per_s": 2.0, "burst": 8, "concurrency": 2}}
STORYBOOKS_CATALOG_TTL_S = 24 * 3600
STORYBOOKS_SEARCH_PAGE_SIZE = 20
STORYBOOKS_IMAGE_MAX_BYTES = 5 * MiB
STORYBOOKS_MAX_PAGES = 60  # pages of one story
# <<< P2f-5 storybooks
# >>> P2f-6 letsread
# Let's Read: CC per book. No published rate limit, so the budgets are our own, modest ones; the bare
# letsreadasia.org is left out (it redirects robots.txt, which the robots gate treats as disallow-all). One
# search is one request per language (3 at most). See docs/source-ledger/letsread.md.
LETSREAD_HOSTS = ("www.letsreadasia.org", "storage.googleapis.com")
LETSREAD_CLASSES: dict[str, dict[str, object]] = {
    "api": {"hosts": ("www.letsreadasia.org",), "rate_per_s": 1.0, "burst": 3, "concurrency": 1},
    "files": {"hosts": ("storage.googleapis.com",), "rate_per_s": 2.0, "burst": 8, "concurrency": 2},
}
LETSREAD_SEARCH_PAGE_SIZE = 20  # the site's own value; the API answered 500 to limit=3
# <<< P2f-6 letsread
# >>> P2f-7 aozora
# 青空文庫 · Aozora Bunko: only works whose copyright has expired (docs/source-ledger/aozora.md). No rate limit is
# published and robots has no group for us, so the budget is our own polite one.
AOZORA_HOSTS = ("www.aozora.gr.jp",)
AOZORA_CLASSES: dict[str, dict[str, object]] = {"site": {"rate_per_s": 0.5, "burst": 1, "concurrency": 1}}
AOZORA_CATALOG_MAX_AGE_S = 7 * 24 * 3600  # the catalogue CSV is re-read weekly
AOZORA_CATALOG_RETRY_S = 600  # after a failed build
AOZORA_CATALOG_MAX_BYTES = 16 * MiB  # the zipped CSV (2 MiB on 2026-12-23)
AOZORA_CSV_MAX_BYTES = 128 * MiB  # the CSV unpacked (17 MiB on 2026-12-23)
AOZORA_TEXT_MAX_BYTES = 8 * MiB  # one work's XHTML
AOZORA_SEARCH_PAGE_SIZE = 20
# <<< P2f-7 aozora
# >>> P2f-8 ebookslibres
# Ebooks libres et gratuits: free non-commercial use (docs/source-ledger/ebookslibres.md). robots Crawl-delay 10.
# The site's usage notice (as reported) allows 50 books per person per day and warns that more than 5 a minute can
# get an address banned; the whole household shares one address, so both are limits for the server.
EBOOKSLIBRES_HOSTS = ("www.ebooksgratuits.com",)
EBOOKSLIBRES_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.1, "burst": 1, "concurrency": 1},
    "download": {"path_prefix": "/newsendbook.php", "rate_per_s": 1 / 15, "burst": 1, "concurrency": 1},
}
EBOOKSLIBRES_DOWNLOADS_PER_DAY = 50  # different books in any 24 hours
EBOOKSLIBRES_CATALOG_MAX_AGE_S = 7 * 24 * 3600  # walk the OPDS catalogue again at most weekly
EBOOKSLIBRES_CATALOG_RETRY_S = 300  # after a failed walk, wait this long before resuming it
# Waits before the walk asks for the same page again after a transport error (the site often resets TLS); the last
# one repeats. A page that still answers an HTTP error after all of them is skipped (never the root
# or a contemporary authors' page).
EBOOKSLIBRES_WALK_BACKOFF_S: tuple[float, ...] = (30, 60, 120, 300, 900, 1800)
EBOOKSLIBRES_CATALOG_MAX_PAGES = 5000  # catalogue pages in one walk (at 10 s each, about 14 hours)
EBOOKSLIBRES_SEARCH_PAGE_SIZE = 20
# <<< P2f-8 ebookslibres
# >>> P2f-9 wolnelektury
# Wolne Lektury: public domain / CC BY-SA 4.0 (docs/source-ledger/wolnelektury.md). The site publishes no rate limit
# and its robots has no Crawl-delay, so the budget is our own polite one.
WOLNELEKTURY_HOSTS = ("wolnelektury.pl",)
# No published limit; our own polite budget. Covers and files (/media/) are counted apart from the API, so a page
# of covers never delays a book's record.
WOLNELEKTURY_CLASSES: dict[str, dict[str, object]] = {
    "api": {"rate_per_s": 1.0, "burst": 3, "concurrency": 2, "exclude_prefixes": ("/media/",)},
    "media": {"rate_per_s": 1.0, "burst": 4, "concurrency": 2, "path_prefix": "/media/"},
}
WOLNELEKTURY_LIST_MAX_AGE_S = (
    7 * 24 * 3600
)  # the saved book list (~5 MB to download) is read again after this
WOLNELEKTURY_LIST_RETRY_S = 600  # after a failed read of the list
WOLNELEKTURY_SEARCH_PAGE_SIZE = 20
WOLNELEKTURY_DETAIL_TTL_S = 600  # one book record serves the work page, the unit list and the file link
WOLNELEKTURY_DETAIL_MAX = 128  # records kept in memory
# <<< P2f-9 wolnelektury
# >>> P2f-10 ganjoor
# گنجور · Ganjoor: CC BY-NC-SA 4.0, household non-commercial use (docs/source-ledger/ganjoor.md). No rate limit is
# published and robots has no Crawl-delay, so the budget is our own polite one.
GANJOOR_HOSTS = ("api.ganjoor.net",)
GANJOOR_CLASSES: dict[str, dict[str, object]] = {"api": {"rate_per_s": 0.5, "burst": 2, "concurrency": 1}}
GANJOOR_LIST_TTL_S = 24 * 3600  # the poet and book lists are read at most once a day
GANJOOR_SEARCH_PAGE_SIZE = 20
GANJOOR_OPEN_MAX_REQUESTS = 40  # one reader open; a background download has the GANJOOR_BOOK_* caps
GANJOOR_BULK_MIN_POEMS = 4  # from this many prose poems in a category, they are read through the poem search
GANJOOR_BULK_PAGE_SIZE = 100  # poems per search answer (about 3 MB; the JSON cap is HTTP_MAX_JSON_BYTES)
GANJOOR_BOOK_MAX_POEM_FETCHES = 800  # poems read one by one (about 27 minutes at this rate)
GANJOOR_BOOK_MAX_TEXT_CHARS = 20_000_000  # text held in memory for one EPUB
# <<< P2f-10 ganjoor
# >>> P2f-11 grisebouille
# Grise Bouille: CC BY-SA 4.0 (docs/source-ledger/grisebouille.md). The site publishes no rate limit and its robots
# has no Crawl-delay; the budget is our own and also covers the page images, which sit on the same paths as the posts.
GRISEBOUILLE_HOSTS = ("grisebouille.net",)
GRISEBOUILLE_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 1.0, "burst": 4, "concurrency": 2}
}
# The comic series (the site also has news, novels, podcast and essay series): French slug -> English slug or None.
GRISEBOUILLE_SERIES: dict[str, str | None] = {
    "depeches-melba": "floss-news",
    "cases-noisette": "frying-panels",
    "tu-sais-quoi": "did-you-know",
    "chez-les-grecs": None,
    "la-fourche": None,
    "comic-trip": "comic-trip-en",
    "la-chaine-meteore": "the-meteor-system",
    "superflu": "superfluous",
    "grease-boy-bullshitgraphic-universe": None,
}
# <<< P2f-11 grisebouille

# Source access levels (WEBTOON, Tapas): link = paste a URL and open on the source; catalog = also list the
# episodes (each opens on the source); read = also show free episodes' images in OneShelf.
SOURCE_ACCESS_LEVELS = ("link", "catalog", "read")

# >>> P2h-11 factbook
# The World Factbook (frozen archive): github.com/factbook/factbook.json, CC0-1.0, profiles in the public domain
# (docs/source-ledger/factbook.md). One request: the tarball of the pinned commit (2.7 MB). No published limit.
FACTBOOK_HOSTS = ("codeload.github.com",)
FACTBOOK_CLASSES: dict[str, dict[str, object]] = {
    "codeload": {"rate_per_s": 0.2, "burst": 2, "concurrency": 2}
}
FACTBOOK_REF = "144d6977b2b01ac1cbd220de754c0a005616760b"
FACTBOOK_TARBALL_MAX_BYTES = 32 * MiB
FACTBOOK_UNPACKED_MAX_BYTES = 128 * MiB  # all files of the archive together (11 MB at the pinned commit)
FACTBOOK_PROFILE_MAX_BYTES = 1 * MiB  # one country's JSON (the largest is 84 KB)
FACTBOOK_TITLE_MAX_CHARS = 60  # a longer "short form" loses its parenthesis
FACTBOOK_SEARCH_PAGE_SIZE = 20
# <<< P2h-11 factbook
# >>> P2i-8 mimieunice
# Mimi & Eunice: CC BY-SA 3.0 (docs/source-ledger/mimieunice.md). No published rate limit, no Crawl-delay; the budget
# is our own and covers the sitemap, the WordPress REST API and the images.
MIMIEUNICE_HOSTS = ("mimiandeunice.com",)
MIMIEUNICE_CLASSES: dict[str, dict[str, object]] = {"site": {"rate_per_s": 1.0, "burst": 4, "concurrency": 2}}
MIMIEUNICE_API_PAGE_SIZE = 100  # the WordPress maximum
MIMIEUNICE_MONTH_MAX_POSTS = 500  # the busiest month has 115
MIMIEUNICE_SKIP_IMAGES = ("MimiEunice-Navigation.jpg",)  # site help inside the first post, not a strip
MIMIEUNICE_COVER_URL = "https://mimiandeunice.com/wp-content/uploads/2010/07/MimiEunice_01-640x199.png"
# <<< P2i-8 mimieunice

# >>> P2i-2 nasa
# NASA e-books (U.S. government works): the list on www.nasa.gov/ebooks/, EPUB or PDF from /wp-content/uploads/.
# No published limit; robots.txt asks 1 s only of another crawler. We stay at that pace. Ledger: nasa.md.
NASA_HOSTS = ("www.nasa.gov",)
NASA_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 1.0, "burst": 4, "concurrency": 2},
}
NASA_CATALOG_TTL_S = 24 * 3600  # the one list page (~340 KiB) kept in memory
NASA_COVER_WIDTH = 600
# <<< P2i-2 nasa

# >>> P2i-7 sandraandwoo
# Sandra and Woo: webcomic by Oliver Knörzer & Puri Andini, CC BY-NC-ND 3.0 (strips shown unaltered). robots.txt
# bars only ia_archiver; no published rate limit, so one request a second.
SANDRAANDWOO_HOSTS = ("www.sandraandwoo.com",)
SANDRAANDWOO_CLASSES: dict[str, dict[str, object]] = {
    "site": {"hosts": SANDRAANDWOO_HOSTS, "rate_per_s": 1.0, "burst": 3, "concurrency": 2},
}
SANDRAANDWOO_INDEX_TTL_S = 6 * 3600  # how long the /archive/ strip list is reused
SANDRAANDWOO_COVER_URL = "https://www.sandraandwoo.com/comics/2008-10-19-a-sly-raccoon.png"  # strip 1
# <<< P2i-7 sandraandwoo

# >>> P2i-1 blackjack
# Give My Regards to Black Jack (Shuho Sato), free to copy and redistribute with title and author credit
# (docs/source-ledger/blackjack.md). robots.txt is 404. No published limit; our own choice. A volume is a zip of
# 317-481 MB holding one image PDF of 329-501 MB; ``files`` covers only those, so a long download never makes the
# volume list or a cover wait.
BLACKJACK_HOSTS = ("densho810.com",)
BLACKJACK_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.5, "burst": 2, "concurrency": 2, "exclude_prefixes": ("/free/dl/",)},
    "files": {"rate_per_s": 0.2, "burst": 2, "concurrency": 2, "path_prefix": "/free/dl/"},
}
# Unpacked PDF size of volumes 1-13, read from each zip's directory (2026-12-24): the size shown while it arrives.
BLACKJACK_PDF_BYTES: dict[str, tuple[int, ...]] = {
    "ja": (
        354097132,
        338861901,
        352447961,
        405223224,
        401991883,
        354567874,
        369251595,
        412652860,
        435550363,
        398185905,
        356259189,
        363999383,
        329138691,
    ),
    "en": (
        419481819,
        395294646,
        404789158,
        468282011,
        450929040,
        406582843,
        424970334,
        473347124,
        500592958,
        458086635,
        409130007,
        421271891,
        377311806,
    ),
}
# <<< P2i-1 blackjack
# >>> P2i-16 mitocw
# MIT OpenCourseWare textbooks (CC BY-NC-SA): a fixed list in the adapter, one PDF per book from ocw.mit.edu.
# robots.txt: allow all, no Crawl-delay (docs/source-ledger/mitocw.md). No published limit.
MITOCW_HOSTS = ("ocw.mit.edu",)
MITOCW_CLASSES: dict[str, dict[str, object]] = {"site": {"rate_per_s": 0.2, "burst": 2, "concurrency": 1}}
# <<< P2i-16 mitocw
# >>> P2i-19 positivenegatives
# PositiveNegatives: non-fiction comics, CC BY-NC-ND 4.0. robots.txt disallows only /wp-admin/; no Crawl-delay or
# published limit (ledger positivenegatives.md), so the budgets are our own modest choice.
POSITIVENEGATIVES_HOSTS = ("positivenegatives.org",)
POSITIVENEGATIVES_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.5, "burst": 2, "concurrency": 2, "exclude_prefixes": ("/wp-content/",)},
    "images": {"rate_per_s": 1.0, "burst": 3, "concurrency": 2, "path_prefix": "/wp-content/"},
}
POSITIVENEGATIVES_LANGS = ("ar", "en", "fr", "es", "pt-br", "de", "ru", "ko", "no", "so", "ny")  # editions
POSITIVENEGATIVES_PAGE_SIZE = 20
# <<< P2i-19 positivenegatives

# >>> P2i-6 tomorrows
# 365tomorrows (365tomorrows.com): daily flash science fiction, CC BY-NC-ND 3.0 (docs/source-ledger/tomorrows.md).
# robots.txt says "Crawl-delay: 10" above its group line, where a parser may not read it: the budget is one
# request per 10 s by declaration.
TOMORROWS_HOSTS = ("365tomorrows.com",)
TOMORROWS_CLASSES: dict[str, dict[str, object]] = {"site": {"rate_per_s": 0.1, "burst": 1, "concurrency": 1}}
TOMORROWS_FIRST_MONTH = "2005-08"
TOMORROWS_INDEX_MAX_AGE_S = 7 * 86400  # title index of the post sitemaps
TOMORROWS_MAX_SITEMAPS = 40  # post sitemaps (8 on 2026-12-24, about 1000 stories each)
TOMORROWS_MONTH_MAX_PAGES = 12  # listing pages of one month (5 stories a page)
TOMORROWS_SEARCH_PAGE_SIZE = 20
TOMORROWS_NAMED_STORIES = 8  # story titles named in one search result
# <<< P2i-6 tomorrows

# >>> P2j-15 freenovels
# Novels their authors released under Creative Commons, each from the author's own site
# (docs/source-ledger/freenovels.md). A fixed list; only the EPUB is downloaded. Neither host has a Crawl-delay or a
# published limit (2026-12-24): the budgets are our own modest choice. "page" is the author's download page.
FREENOVELS_HOSTS = ("craphound.com", "www.rudyrucker.com")
FREENOVELS_CLASSES: dict[str, dict[str, object]] = {
    "doctorow": {"hosts": ("craphound.com",), "rate_per_s": 0.2, "burst": 2, "concurrency": 1},
    "rucker": {"hosts": ("www.rudyrucker.com",), "rate_per_s": 0.2, "burst": 2, "concurrency": 1},
}
FREENOVELS_BOOKS: dict[str, dict[str, str]] = {
    "little-brother": {
        "title": "Little Brother",
        "authors": "Cory Doctorow",
        "page": "https://craphound.com/littlebrother/download/",
        "file": "https://craphound.com/littlebrother/Cory_Doctorow_-_Little_Brother.epub",
        "licence": "CC BY-NC-SA 3.0",
        "about": "a young hacker against a surveillance state (young adult)",
    },
    "down-and-out": {
        "title": "Down and Out in the Magic Kingdom",
        "authors": "Cory Doctorow",
        "page": "https://craphound.com/down/download/",
        "file": "https://craphound.com/down/Cory_Doctorow_-_Down_and_Out_in_the_Magic_Kingdom.epub",
        "licence": "CC BY-NC-ND 1.0",
        "about": "science fiction: a reputation economy at Walt Disney World",
    },
    "eastern-standard-tribe": {
        "title": "Eastern Standard Tribe",
        "authors": "Cory Doctorow",
        "page": "https://craphound.com/est/download/",
        "file": "https://craphound.com/est/Cory_Doctorow_-_Eastern_Standard_Tribe.epub",
        "licence": "CC BY-NC-ND 1.0",
        "about": "science fiction: online tribes divided by time zone",
    },
    "someone-comes-to-town": {
        "title": "Someone Comes to Town, Someone Leaves Town",
        "authors": "Cory Doctorow",
        "page": "https://craphound.com/someone/download/",
        "file": "https://craphound.com/someone/Cory_Doctorow_-_Someone_Comes_to_Town_Someone_Leaves_Town.epub",
        "licence": "CC BY-NC-ND 2.0",
        "about": "contemporary fantasy set in Toronto",
    },
    "makers": {
        "title": "Makers",
        "authors": "Cory Doctorow",
        "page": "https://craphound.com/makers/download/",
        "file": "https://craphound.com/makers/Cory_Doctorow_-_Makers.epub",
        "licence": "CC BY-NC-SA 3.0",
        "about": "science fiction about inventors and a new economy",
    },
    "great-big-beautiful-tomorrow": {
        "title": "The Great Big Beautiful Tomorrow",
        "authors": "Cory Doctorow",
        "page": "https://craphound.com/gbbt/download/",
        "file": "https://craphound.com/gbbt/Cory_Doctorow_-_Great_Big_Beautiful_Tomorrow.epub",
        "licence": "CC BY-NC-SA 3.0",
        "about": "a post-human science fiction novella",
    },
    "rapture-of-the-nerds": {
        "title": "The Rapture of the Nerds",
        "authors": "Cory Doctorow, Charles Stross",
        "page": "https://craphound.com/rotn/download/",
        "file": "https://craphound.com/rotn/Cory_Doctorow_and_Charles_Stross_-_Rapture_of_the_Nerds.epub",
        "licence": "CC BY-NC-ND 3.0",
        "about": "comic science fiction after the singularity",
    },
    "postsingular": {
        "title": "Postsingular",
        "authors": "Rudy Rucker",
        "page": "https://www.rudyrucker.com/postsingular/cc_downloads/",
        "file": "https://www.rudyrucker.com/postsingular/cc_downloads/postsingular_rudy_rucker_2021.epub",
        "licence": "CC BY-NC-ND",
        "about": "science fiction: nanomachines and the singularity",
    },
}
# <<< P2j-15 freenovels

SOURCE_DEFAULT_SETTINGS: dict[str, dict[str, object]] = {
    "mangadex": {"data_saver": False},
    "blackjack": {},
    "gutenberg": {},
    "3asq": {},
    "noorbook": {},
    "safahat": {},
    "arxiv": {},
    "standardebooks": {},
    "archive": {},
    "openiti": {},
    "aco": {},
    "peppercarrot": {},
    "openstax": {},
    "factbook": {},
    "nasa": {},
    "mitocw": {},
    "tomorrows": {},
    "dadd": {},
    "wikisource": {},
    "oapen": {},
    "fadedpage": {},
    "xkcd": {},
    "enwikisource": {},
    "arwikibooks": {},
    "arwikiquote": {},
    "enwikibooks": {},
    "enwikiquote": {},
    "arwikiversity": {},
    "enwikiversity": {},
    "storybooks": {},
    "letsread": {},
    "aozora": {},
    "ebookslibres": {},
    "wolnelektury": {},
    "ganjoor": {},
    "eswikisource": {},
    "dewikisource": {},
    "itwikisource": {},
    "fawikisource": {},
    "trwikisource": {},
    "urwikisource": {},
    "siyavula": {},
    "grisebouille": {},
    "mimieunice": {},
    "webtoon": {"access": "link"},
    "tapas": {"access": "link"},
    "sandraandwoo": {},
    "greentea": {},
    "fake": {},
    "positivenegatives": {},
    "freenovels": {},
}
SOURCE_ORDER = (
    "mangadex",
    "3asq",
    "noorbook",
    "safahat",
    "aco",
    "openiti",
    "wikisource",
    "arwikibooks",
    "arwikiquote",
    "arwikiversity",
    "archive",
    "peppercarrot",
    "dadd",
    "storybooks",
    "positivenegatives",
    "gutenberg",
    "standardebooks",
    "fadedpage",
    "enwikisource",
    "enwikibooks",
    "enwikiquote",
    "enwikiversity",
    "oapen",
    "openstax",
    "siyavula",
    "factbook",
    "nasa",
    "mitocw",
    "greentea",
    "freenovels",
    "letsread",
    "tomorrows",
    "xkcd",
    "grisebouille",
    "mimieunice",
    "sandraandwoo",
    "blackjack",
    "aozora",
    "ebookslibres",
    "wolnelektury",
    "ganjoor",
    "eswikisource",
    "dewikisource",
    "itwikisource",
    "fawikisource",
    "trwikisource",
    "urwikisource",
    "arxiv",
    "webtoon",
    "tapas",
    "local",  # phase 3: imported files (ملفاتي · My files); no network, no host classes
)

LATEST_CACHE_TTL_S = 600  # E43, in the search cache (memory only)
LATEST_ROW_LIMIT = 20
LATEST_MAX_PAGE = 10
TRACK_PREF_MAX_GROUPS = 5
TRACK_PREF_GROUP_MAX_CHARS = 80
SOURCE_LIST_MAX = (
    200  # source ids in one list (hidden, Discover, search, smart shelf): above the number of sources
)
TARGET_FIRST_PAGE_COLD_WEBCOMIC_S = 2.5  # S-1b (only at access "read")
TARGET_BOOK_FILE_OVERHEAD_S = 1.0  # S-8: first EPUB spine item <= download time + 1 s
TARGET_SEARCH_FIRST_ANSWER_S = 3.0  # S-9 medians, live
TARGET_SEARCH_FIRST_ANSWER_ARXIV_S = 4.0

PROFILE_CONTENT_LANGUAGES_BY_UI: dict[str, list[str]] = {"ar": ["ar", "en"], "en": ["en"]}
PROFILE_CONTENT_LANGUAGES_MAX = 20  # more than Settings, Reading offers, so all of them can be chosen
PROFILE_SETTINGS_DEFAULTS: dict[str, object] = {
    "reader_pages": {"mode": "auto", "direction": "auto", "fit": "auto", "spread": "auto"},
    "reader_book": {
        "theme": "light",
        "font": "serif",
        "font_scale": 1.0,
        "line_height": 1.6,
        "measure": "normal",
    },
    "content_filter": PROFILE_CONTENT_FILTER_DEFAULT,
    "auto_download": {"next_units": 0},  # O-20 / INV-8: off by default
}

# ---- phase 3: files (docs/plan/phase-3.md 4.1; owner decisions O-16..O-20 decided 2026-12-19, provisional) ----
# storage roots (ARCHITECTURE 8.4 / 8.7)
ROOT_MARKER_NAME = ".oneshelf-root"  # JSON {root_id, kind, install_id, created_at}
ROOT_RECHECK_S = 60  # background re-stat of every marker
CONTENT_LIBRARY_DIR = "library"
CONTENT_STAGING_DIR = ".oneshelf/staging"
BACKUP_DEFAULT_SUBDIR = ".oneshelf/backups"
CONTENT_MIN_FREE_BYTES_DEFAULT = 20 * GiB  # O-20 floor; E55 changes it
PATH_COMPONENT_MAX_BYTES = 120
# downloads (O-16, O-17)
DOWNLOAD_WORKERS = 2
DOWNLOAD_MAX_RUNNING_PER_SOURCE = 1
DOWNLOAD_REQUEST_MAX_UNITS = 500
DOWNLOAD_RETRY_BASE_S = 60
DOWNLOAD_RETRY_MAX_S = 6 * 3600
DOWNLOAD_MAX_ATTEMPTS = 8  # full jitter
DOWNLOAD_SPACE_RETRY_S = 300  # the disk has room, but not for this job: look again after this long
DOWNLOAD_PREEMPT_BACKOFF_S = 30  # a preempted job waits this long, no attempt consumed
DOWNLOAD_CHUNK_BYTES = 256 * KiB  # preemption is checked between chunks
DOWNLOAD_JOB_RETENTION_S = 7 * 86400  # done/cancelled jobs pruned after this (API-ASYNC-007)
DOWNLOADS_NEVER = ("webtoon", "tapas")  # not an owner setting (terms forbid permanent copies)
SOURCE_DOWNLOADS_DEFAULT: dict[str, bool] = {
    "mangadex": True,
    "gutenberg": True,
    "3asq": True,
    "noorbook": False,  # O-16: v1 rights `reader_cache_only`; the owner may switch it on
    "safahat": True,
    "arxiv": True,
    "standardebooks": True,
    "archive": True,  # open licence or public-domain mark only (ARCHIVE_LICENSE_PATTERNS)
    "openiti": True,  # CC BY-NC-SA 4.0, household non-commercial use
    "aco": True,  # public domain
    "peppercarrot": True,  # CC BY 4.0
    "openstax": True,  # CC licences
    "factbook": True,  # public domain; repository CC0-1.0
    "nasa": True,  # U.S. government works
    "mitocw": True,  # CC BY-NC-SA, household non-commercial use
    "tomorrows": True,  # CC BY-NC-ND 3.0, household non-commercial use
    "dadd": True,  # CC BY-SA / BY-NC-SA, household non-commercial use
    "wikisource": True,  # CC BY-SA 4.0
    "oapen": True,  # open-access licences
    "fadedpage": True,  # public domain in Canada
    "xkcd": True,  # CC BY-NC 2.5, household non-commercial use
    "enwikisource": True,  # CC BY-SA 4.0
    "arwikibooks": True,  # CC BY-SA 4.0
    "arwikiquote": True,  # CC BY-SA 4.0
    "enwikibooks": True,  # CC BY-SA 4.0
    "enwikiquote": True,  # CC BY-SA 4.0
    "arwikiversity": True,  # CC BY-SA 4.0
    "enwikiversity": True,  # CC BY-SA 4.0
    "storybooks": True,  # CC BY / BY-NC per story
    "letsread": True,  # CC per book
    "aozora": True,  # public domain
    "ebookslibres": True,  # free non-commercial use; robots Crawl-delay 10
    "wolnelektury": True,  # public domain / CC BY-SA 4.0
    "ganjoor": True,  # CC BY-NC-SA 4.0, household non-commercial use
    "eswikisource": True,  # CC BY-SA 4.0
    "dewikisource": True,  # CC BY-SA 4.0
    "itwikisource": True,  # CC BY-SA 4.0
    "fawikisource": True,  # CC BY-SA 4.0
    "trwikisource": True,  # CC BY-SA 4.0
    "urwikisource": True,  # CC BY-SA 4.0
    "grisebouille": True,  # CC BY-SA 4.0
    "mimieunice": True,  # CC BY-SA 3.0
    "sandraandwoo": True,  # CC BY-NC-ND 3.0: unaltered copies, household non-commercial use
    "blackjack": True,  # free reuse with credit (densho810.com terms)
    "local": False,
    "fake": True,
    "siyavula": True,  # CC BY-ND, the PDF unaltered
    "greentea": True,  # CC BY-NC(-SA) / GNU FDL, household non-commercial use
    "positivenegatives": True,  # CC BY-NC-ND: an unaltered personal copy
    "freenovels": True,  # CC per book, the EPUB unaltered, household non-commercial use
}
AUTO_DOWNLOAD_MAX_NEXT = 3  # O-20; profile setting auto_download.next_units 0..3, default 0
# CBZ (written by downloads, read by the reader and the importer)
CBZ_MAX_BYTES = 2 * GiB
CBZ_MAX_PAGES = 2000
CBZ_MAX_ENTRIES = 4000
CBZ_MAX_RATIO = 100
CBZ_RATIO_MIN_ENTRY_BYTES = 64 * KiB  # the ratio guard only judges entries bigger than this (like EPUB)
CBZ_COMIC_INFO_MAX_BYTES = 256 * KiB
# imports (O-18)
IMPORT_MAX_BYTES = {"cbz": CBZ_MAX_BYTES, "epub": BOOK_MAX_BYTES, "pdf": PDF_MAX_BYTES}
IMPORT_NAME_MAX_CHARS = 200
# reader, local files
LOCAL_OPEN_HANDLES = 8  # LRU of open CBZ zip handles
# backup (O-19)
BACKUP_TIME_DEFAULT = "04:30"
BACKUP_KEEP_DAILY_DEFAULT = 7
BACKUP_KEEP_WEEKLY_DEFAULT = 4
BACKUP_STEP_PAGES = 1024  # sqlite3 backup(pages=, sleep=) on the HDD
BACKUP_STEP_SLEEP_S = 0.02
BACKUP_MAX_STEPPED_RESTARTS = (
    2  # then one snapshot pass: a busy database could restart a stepped copy forever
)
BACKUP_CATCH_UP_DELAY_S = 600  # a missed nightly run starts this long after startup
# speed targets (plan 5)
TARGET_LOCAL_RAM_OPEN_MS = 150
TARGET_LOCAL_DISK_OPEN_MS = 400
TARGET_LOCAL_EPUB_FIRST_OPEN_MS = 1000
TARGET_PREEMPT_MS = 500
TARGET_BACKUP_WRITE_STALL_MS = 250
TARGET_LOCAL_INDEX_LOAD_MS = 150
# ---- phase 4: follow & notifications (docs/plan/phase-4.md §4.1; provisional owner decisions marked O-21..O-25) ----
# scheduled checks (BACKGROUND priority, grouped by source; ARCHITECTURE 7.2)
FOLLOW_CHECK_INTERVAL_S = 12 * 3600  # O-21: ~12 h between checks of one followed track
FOLLOW_CHECK_JITTER_S = 3600  # next check = interval + uniform(-jitter, +jitter): checks never bunch up
FOLLOW_FULL_CHECK_EVERY_S = (
    7 * 86400
)  # a progressive source (3asq) reads its whole chapter list at most this often
FOLLOW_FIRST_CHECK_DELAY_S = 120  # a follow without a usable baseline is checked this soon (full check)
FOLLOW_RETRY_BASE_S = 1800  # a failed check retries after base * 2**(failures-1), full jitter, capped at
FOLLOW_RETRY_MAX_S = 12 * 3600  # ... this (never sooner than a source's Retry-After)
FOLLOW_SUSPICIOUS_RECHECK_S = 2 * 3600  # a suspicious track gets a full re-check after this
FOLLOW_SCHEDULER_TICK_S = 60  # the scheduler wakes this often to look for due tracks
FOLLOW_SCHEDULER_START_DELAY_S = 60  # first tick after startup (a short-lived test app never runs a check)
FOLLOW_CHECK_BATCH = 50  # due tracks taken per tick
FOLLOW_CHECK_PARALLEL_SOURCES = (
    2  # source groups checked at the same time; one source's checks run in sequence
)
FOLLOW_CHECK_SPACING_S = 2.0  # pause between two checks of one source group (on top of the governor budget)
FOLLOW_MANUAL_CHECK_MIN_S = 600  # E69 "check now" at most once per track per 10 minutes
FOLLOW_UNDO_WINDOW_S = 600  # E64 restores an unfollow this long after E63; the sweep purges it afterwards
FOLLOW_SWEEP_INTERVAL_S = 3600  # purge expired unfollows, prune notifications, drop orphan watches
FOLLOW_MAX_PER_PROFILE = 2000
FOLLOW_REFRESH_RETRY_S = 60  # a user's refresh of the same track is running: look again after this
FOLLOW_SCHEDULER_STOP_JOIN_S = 5.0  # stop() waits at most this long for the scheduler thread
# one-shot book sources: a "new chapter" never comes, so their tracks are not followable (O-22)
FOLLOW_EXCLUDED_SOURCES = ("gutenberg", "standardebooks", "arxiv", "safahat", "noorbook", "local")
# incremental checks of these sources read only the first chapter-list page (newest first); full checks read all
FOLLOW_FIRST_PAGE_ONLY_SOURCES = ("3asq",)
# INV-1 suspicious catalogue (library/catalog_trust.py)
CATALOG_SUSPICIOUS_MIN_LOST = 5
CATALOG_SUSPICIOUS_MIN_FRACTION = 0.5
CATALOG_SUSPICIOUS_CONFIRM_MIN_S = (
    1800  # the second agreeing complete check counts only this long after the first
)
# notifications (INV-22)
NOTIFY_UNITS_MAX = 50  # unit ids stored per notification (unit_count may be larger)
NOTIFY_PREVIEW_UNITS = 3  # units listed in a Notification answer
NOTIFICATIONS_PAGE_DEFAULT = 30
NOTIFICATIONS_PAGE_MAX = 100
NOTIFICATIONS_KEEP_DAYS = 90  # O-23: older notifications (read or unread) are pruned by the sweep
NOTIFICATIONS_KEEP_MAX = 500  # per profile
# live events (SSE, E68)
EVENTS_HEARTBEAT_S = 25  # ':' comment line so proxies keep the stream open
EVENTS_RETRY_MS = 5000  # 'retry:' sent to the browser's EventSource
EVENTS_QUEUE_MAX = 64  # per connection; on overflow the connection gets one 'resync' and the rest is dropped
EVENTS_REPLAY_MAX = 64  # per profile ring buffer for Last-Event-ID
EVENTS_MAX_PER_PROFILE = 8  # open streams per profile (tabs/devices); the oldest is closed beyond this
EVENTS_MAX_TOTAL = 256  # several families; an open stream costs one small queue
SHUTDOWN_GRACE_S = (
    10  # open requests get this long to finish when the server stops; event streams end at once
)
# ---- phase 5: Organise (docs/plan/phase-5.md 4.1). Every figure is a cap per profile unless stated. -------------
COLLECTIONS_MAX = 200
COLLECTION_ITEMS_MAX = 2000  # per collection
COLLECTION_NAME_MAX_CHARS = 60  # mirrored by the 0006 CHECK
COLLECTION_DESCRIPTION_MAX_CHARS = 500
COLLECTION_COVER_IDS = 4  # covers shown on a collection row
TAGS_MAX = 500
TAGS_PER_WORK_MAX = 20
TAG_NAME_MAX_CHARS = 40
NOTE_MAX_CHARS = 20_000  # one private note per work
OP_ID_MIN_CHARS = 8  # client operation ids (UUIDv4 from crypto.randomUUID in practice)
OP_ID_MAX_CHARS = 64
BOOKMARKS_PER_UNIT_MAX = 200
BOOKMARK_LABEL_MAX_CHARS = 120
HIGHLIGHTS_PER_UNIT_MAX = 500
HIGHLIGHT_QUOTE_MAX_CHARS = 2000
HIGHLIGHT_CONTEXT_MAX_CHARS = 64  # prefix / suffix kept around an EPUB quote for re-anchoring
HIGHLIGHT_NOTE_MAX_CHARS = 2000
CORRECTION_TITLE_MAX_CHARS = 300
SMART_SHELVES_MAX = 50
SMART_SHELF_NAME_MAX_CHARS = 60
SMART_QUERY_MAX_IDS = 20  # ids per list in a SmartQuery
SMART_QUERY_TEXT_MAX_CHARS = 100
SMART_QUERY_MAX_STATES = 3  # literal values of SmartState
SMART_QUERY_MAX_CONTENT_TYPES = 9  # literal values of ContentType
SMART_SHELF_ITEMS_MAX = 500  # one evaluation answers at most this many works (truncated = true beyond)
# reading history (batched in memory, flushed in the background: never a database write per page or per PUT)
HISTORY_ENABLED_DEFAULT = True  # profile setting `history_enabled` (a bare JSON bool)
HISTORY_FLUSH_INTERVAL_S = 60  # one background transaction per flush (and at shutdown)
HISTORY_SESSION_GAP_S = 900  # a pause longer than this between two notes starts a new session
HISTORY_ACTIVE_GAP_CAP_S = 180  # at most this much of the time between two notes counts as reading
HISTORY_OPEN_SESSIONS_MAX = 1000  # bounded memory: past this the oldest open session is closed and flushed
HISTORY_PAGE_DEFAULT = 50
HISTORY_PAGE_MAX = 100
STATS_RANGES = ("7d", "30d", "365d", "all")
STATS_TOP_WORKS = 5

# ---- the owner's monitoring page and limits per account (ARCHITECTURE 4.7) ----
ACCOUNT_STORAGE_GIB_DEFAULT = 20  # saved files of one account, the people it added included
ACCOUNT_DOWNLOADS_PER_DAY_DEFAULT = 100  # chapters or books in any 24 hours
OTHERS_TOTAL_GIB_DEFAULT = 200  # everyone but the owner, together: many new accounts cannot fill the disk
ACCOUNT_LIMIT_MAX = 100_000
MONITOR_UNLOCK_S = 900  # how long the PIN opens the page, however busy it is
MONITOR_DELETE_BATCH = 20  # files deleted per request

# >>> P2h-12 ipv4
# A host with a dead IPv6 address (seen from the home server: wolnelektury.pl) cost HTTP_CONNECT_TIMEOUT_S per new
# connection. The first IPv6 attempt to a dual-stack host gets this short timeout, then IPv4 is used.
HTTP_IPV6_CONNECT_TIMEOUT_S = 1.5
HTTP_IPV4_PREFER_S = 6 * 3600  # how long that answer is remembered before IPv6 is tried again
# <<< P2h-12 ipv4
# >>> P2i-11 siyavula
# Siyavula open textbooks: the /read page lists every book; PDFs (CC BY-ND) under /downloads/books on the same host.
# No published limit and no Crawl-delay; a download has its own class, so it never holds up search or covers.
SIYAVULA_CATALOG_TTL_S = 24 * 3600  # one ~250 KiB page, kept in memory
SIYAVULA_HOSTS = ("www.siyavula.com",)
SIYAVULA_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.5, "burst": 4, "concurrency": 1, "exclude_prefixes": ("/downloads/",)},
    "files": {"rate_per_s": 0.5, "burst": 2, "concurrency": 1, "path_prefix": "/downloads/"},
}
# <<< P2i-11 siyavula

# >>> P2i-18 greentea
# Green Tea Press (Allen Downey): free textbooks as PDF, licence per book. A fixed list, so search needs no
# request; only the PDF is downloaded. robots.txt Crawl-delay: 10 (2026-12-24). The licence is the one the PDF
# itself states (docs/source-ledger/greentea.md). "page" is the book's page under /wp/.
GREENTEA_HOSTS = ("greenteapress.com",)
GREENTEA_CLASSES: dict[str, dict[str, object]] = {
    "site": {"rate_per_s": 0.1, "burst": 1, "concurrency": 1},
}
GREENTEA_BOOKS: dict[str, dict[str, str]] = {
    "think-python-2e": {
        "title": "Think Python, 2nd edition",
        "authors": "Allen B. Downey",
        "page": "think-python-2e",
        "file": "thinkpython2/thinkpython2.pdf",
        "licence": "CC BY-NC 3.0",
        "about": "programming in Python for beginners",
    },
    "think-stats-2e": {
        "title": "Think Stats, 2nd edition",
        "authors": "Allen B. Downey",
        "page": "think-stats-2e",
        "file": "thinkstats2/thinkstats2.pdf",
        "licence": "CC BY-NC-SA 4.0",
        "about": "probability and statistics, data analysis in Python",
    },
    "think-dsp": {
        "title": "Think DSP",
        "authors": "Allen B. Downey",
        "page": "think-dsp",
        "file": "thinkdsp/thinkdsp.pdf",
        "licence": "CC BY-NC-SA 4.0",
        "about": "digital signal processing in Python",
    },
    "think-complexity-2e": {
        "title": "Think Complexity, 2nd edition",
        "authors": "Allen B. Downey",
        "page": "think-complexity-2e",
        "file": "complexity2/thinkcomplexity2.pdf",
        "licence": "CC BY-NC-SA 4.0",
        "about": "complexity science, networks, automata, Python",
    },
    "think-java-2e": {
        "title": "Think Java, 2nd edition",
        "authors": "Allen B. Downey, Chris Mayfield",
        "page": "think-java-2e",
        "file": "thinkjava7/thinkjava2.pdf",
        "licence": "CC BY-NC-SA 4.0",
        "about": "computer science and programming in Java",
    },
    "think-data-structures": {
        "title": "Think Data Structures",
        "authors": "Allen B. Downey",
        "page": "think-data-structures",
        "file": "thinkdast/thinkdast.pdf",
        "licence": "CC BY-NC-SA 3.0",
        "about": "algorithms and information retrieval in Java",
    },
    "physical-modeling-in-matlab": {
        "title": "Physical Modeling in MATLAB",
        "authors": "Allen B. Downey",
        "page": "physical-modeling-in-matlab",
        "file": "matlab/PhysicalModelingInMatlab4.pdf",
        "licence": "CC BY-NC 4.0",
        "about": "modeling and simulation in MATLAB and GNU Octave",
    },
    "think-os": {
        "title": "Think OS",
        "authors": "Allen B. Downey",
        "page": "think-os",
        "file": "thinkos/thinkos.pdf",
        "licence": "CC BY-NC-SA 4.0",
        "about": "operating systems and C",
    },
    "think-cpp": {
        "title": "Think C++",
        "authors": "Allen B. Downey",
        "page": "think-c",
        "file": "thinkcpp/thinkCScpp.pdf",
        "licence": "CC BY-NC-SA 4.0",
        "about": "introduction to programming in C++",
    },
    "think-ocaml": {
        "title": "Think OCaml",
        "authors": "Allen Downey, Nicholas Monje",
        "page": "think-ocaml",
        "file": "thinkocaml/thinkocaml.pdf",
        "licence": "GNU FDL 1.1 or later",
        "about": "functional programming in OCaml",
    },
    "semaphores": {
        "title": "The Little Book of Semaphores",
        "authors": "Allen B. Downey",
        "page": "semaphores",
        "file": "semaphores/LittleBookOfSemaphores.pdf",
        "licence": "CC BY-NC-SA 4.0",
        "about": "synchronization and concurrent programming",
    },
}
# <<< P2i-18 greentea
