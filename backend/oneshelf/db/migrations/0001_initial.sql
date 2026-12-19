CREATE TABLE app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

CREATE TABLE profiles (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 40),
    avatar      TEXT NOT NULL CHECK (length(avatar) BETWEEN 1 AND 16),
    color       TEXT NOT NULL CHECK (color IN ('forest','olive','clay','sky','plum','sand')),
    is_owner    INTEGER NOT NULL DEFAULT 0 CHECK (is_owner IN (0,1)),
    ui_language TEXT NOT NULL DEFAULT 'ar' CHECK (ui_language IN ('ar','en')),
    pin_hash    TEXT CHECK (pin_hash IS NULL OR pin_hash LIKE 'scrypt$%'),   -- owner PIN, salted scrypt (§4.4); never the PIN itself
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    CHECK (is_owner = 0 OR pin_hash IS NOT NULL)                            -- the owner always has a PIN (O-3)
) STRICT;
CREATE UNIQUE INDEX profiles_one_owner ON profiles(is_owner) WHERE is_owner = 1;
CREATE UNIQUE INDEX profiles_name_uq   ON profiles(lower(name));

CREATE TABLE sessions (
    token_hash      TEXT PRIMARY KEY,       -- sha256 hex of the cookie token; the token itself is never stored
    profile_id      TEXT REFERENCES profiles(id) ON DELETE SET NULL,
    client_label    TEXT,
    pin_verified_at TEXT,                   -- owner sessions: last PIN verification; NULL = locked (§4.4)
    created_at      TEXT NOT NULL,
    last_seen_at    TEXT NOT NULL           -- flushed from memory in batches, never written per request (§4.2)
) STRICT;
CREATE INDEX sessions_profile ON sessions(profile_id);

CREATE TABLE profile_settings (
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    key        TEXT NOT NULL,               -- 'content_languages', 'reader_pages', 'reader_book', 'content_filter' (owner-written)
    value_json TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, key)
) STRICT, WITHOUT ROWID;

CREATE TABLE sources (
    id            TEXT PRIMARY KEY,         -- adapter id: 'mangadex', 'gutenberg', 'fake'
    enabled       INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    settings_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(settings_json)),
    updated_at    TEXT NOT NULL
) STRICT;

CREATE TABLE works (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    original_title TEXT,
    content_type   TEXT NOT NULL DEFAULT 'unknown' CHECK (content_type IN
                     ('manga','manhwa','manhua','comic','book','novel','paper','other','unknown')),
    creator        TEXT,
    description    TEXT,
    content_rating TEXT CHECK (content_rating IS NULL OR content_rating IN
                     ('safe','suggestive','erotica','pornographic')),   -- as the source rates it; NULL = unrated (§4.5)
    search_key     TEXT NOT NULL,           -- core.text.normalize_key(title + ' ' + original_title)
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
) STRICT;

CREATE TABLE tracks (
    id                 TEXT PRIMARY KEY,
    work_id            TEXT NOT NULL REFERENCES works(id),
    source_id          TEXT NOT NULL REFERENCES sources(id),
    source_key         TEXT NOT NULL,       -- the source's id for the work (MangaDex manga UUID, Gutenberg number)
    language           TEXT NOT NULL,       -- lowercase tag as the source names it ('ar', 'en', 'pt-br'); 'und' if unknown
    title              TEXT NOT NULL,
    source_url         TEXT,                -- human page on the source, for "open on source"
    cover_url          TEXT,
    reading_direction  TEXT NOT NULL DEFAULT 'auto' CHECK (reading_direction IN ('auto','ltr','rtl','vertical')),
    catalog_fetched_at TEXT,
    catalog_complete   INTEGER NOT NULL DEFAULT 0 CHECK (catalog_complete IN (0,1)),
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    UNIQUE (source_id, source_key, language)
) STRICT;
CREATE INDEX tracks_work ON tracks(work_id);

CREATE TABLE units (
    id            TEXT PRIMARY KEY,
    track_id      TEXT NOT NULL REFERENCES tracks(id),
    source_key    TEXT NOT NULL,            -- MangaDex chapter UUID; Gutenberg book number; 3asq chapter slug; Noor Book page path
    title         TEXT,
    number        TEXT,                     -- display only ('10.5'); never identity, never used for ordering
    volume        TEXT,
    unit_type     TEXT NOT NULL DEFAULT 'chapter' CHECK (unit_type IN ('chapter','one_shot','special','other')),
    source_order  REAL NOT NULL,
    published_at  TEXT,
    availability  TEXT NOT NULL DEFAULT 'unknown' CHECK (availability IN ('available','external','unavailable','unknown')),
    external_url  TEXT,                     -- set when availability = 'external' (e.g. official publisher chapter)
    groups_json   TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(groups_json)),   -- scanlation/credit names
    page_count    INTEGER CHECK (page_count IS NULL OR page_count >= 0),
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    missing_since TEXT,                     -- set only after a COMPLETE catalogue no longer lists it
    UNIQUE (track_id, source_key)
) STRICT;
CREATE INDEX units_order ON units(track_id, source_order);

CREATE TABLE covers (
    id           TEXT PRIMARY KEY,          -- sha256(source_id || '\n' || url), first 32 hex chars
    source_id    TEXT NOT NULL REFERENCES sources(id),
    url          TEXT NOT NULL,
    file_name    TEXT,                      -- under data/cache/covers/; NULL until first fetched
    media_type   TEXT,
    fetched_at   TEXT,
    last_used_at TEXT NOT NULL
) STRICT;

CREATE TABLE shelf_entries (
    profile_id   TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    work_id      TEXT NOT NULL REFERENCES works(id),
    added_at     TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    is_favorite  INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0,1)),
    completed_at TEXT,
    PRIMARY KEY (profile_id, work_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX shelf_recent ON shelf_entries(profile_id, updated_at DESC);
CREATE INDEX shelf_work   ON shelf_entries(work_id);

CREATE TABLE reading_state (
    profile_id   TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    unit_id      TEXT NOT NULL REFERENCES units(id),
    work_id      TEXT NOT NULL REFERENCES works(id),   -- denormalized (unit → track → work) for "continue" queries
    state        TEXT NOT NULL CHECK (state IN ('unread','partial','read')),
    locator_json TEXT CHECK (locator_json IS NULL OR json_valid(locator_json)),
    fraction     REAL CHECK (fraction IS NULL OR (fraction >= 0 AND fraction <= 1)),
    revision     INTEGER NOT NULL CHECK (revision >= 1),
    client_id    TEXT,
    client_label TEXT,
    updated_at   TEXT NOT NULL,
    PRIMARY KEY (profile_id, unit_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX reading_state_recent ON reading_state(profile_id, updated_at DESC);
CREATE INDEX reading_state_work   ON reading_state(profile_id, work_id, updated_at DESC);
CREATE INDEX reading_state_unit   ON reading_state(unit_id);
