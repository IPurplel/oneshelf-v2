-- Phase 5 (Organise): collections, tags, notes, bookmarks, highlights, reading history, metadata corrections,
-- smart shelves (docs/plan/phase-5.md 4.2). Every table is PER PROFILE: profile_id is the first primary-key column
-- with ON DELETE CASCADE (ARCHITECTURE 5.4), every repo statement names profile_id, and ids are UUIDv4 TEXT.
-- Self-contained: it references only phase-1 tables (profiles, works, units) and its own, so it applies after 0003
-- on main and after phase 3's 0004 / phase 4's 0005 alike (merge order 3 -> 4 -> 5).
-- name_key = core.text.normalize_key(name): case- and Arabic-folding uniqueness, computed in Python.
-- op_id = the client's operation id for a create (idempotent replay, API-REL-001); unique per profile.

CREATE TABLE collections (
    profile_id  TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    id          TEXT NOT NULL,
    name        TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 60),
    name_key    TEXT NOT NULL CHECK (length(name_key) >= 1),
    description TEXT CHECK (description IS NULL OR length(description) <= 500),
    position    INTEGER NOT NULL CHECK (position >= 0),          -- order among the profile's collections
    op_id       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (profile_id, id)
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX collections_name_uq ON collections(profile_id, name_key);
CREATE UNIQUE INDEX collections_op_uq ON collections(profile_id, op_id);
CREATE INDEX collections_order ON collections(profile_id, position);

CREATE TABLE collection_items (                                  -- multi-membership, manual order (FEAT-ORG-001)
    profile_id    TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    collection_id TEXT NOT NULL,
    work_id       TEXT NOT NULL REFERENCES works(id),
    position      INTEGER NOT NULL CHECK (position >= 0),
    added_at      TEXT NOT NULL,
    PRIMARY KEY (profile_id, collection_id, work_id),
    FOREIGN KEY (profile_id, collection_id) REFERENCES collections(profile_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;
CREATE INDEX collection_items_order ON collection_items(profile_id, collection_id, position);
CREATE INDEX collection_items_work ON collection_items(profile_id, work_id);
CREATE INDEX collection_items_work_fk ON collection_items(work_id);

CREATE TABLE tags (
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    id         TEXT NOT NULL,
    name       TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 40),
    name_key   TEXT NOT NULL CHECK (length(name_key) >= 1),
    op_id      TEXT,                                             -- NULL when created by naming it on a work (E87)
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, id)
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX tags_name_uq ON tags(profile_id, name_key);
CREATE UNIQUE INDEX tags_op_uq ON tags(profile_id, op_id) WHERE op_id IS NOT NULL;

CREATE TABLE work_tags (
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    tag_id     TEXT NOT NULL,
    work_id    TEXT NOT NULL REFERENCES works(id),
    added_at   TEXT NOT NULL,
    PRIMARY KEY (profile_id, tag_id, work_id),
    FOREIGN KEY (profile_id, tag_id) REFERENCES tags(profile_id, id) ON DELETE CASCADE
) STRICT, WITHOUT ROWID;
CREATE INDEX work_tags_work ON work_tags(profile_id, work_id);
CREATE INDEX work_tags_work_fk ON work_tags(work_id);

CREATE TABLE work_notes (                                        -- one private note per work; revision CAS
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    work_id    TEXT NOT NULL REFERENCES works(id),
    body       TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 20000),   -- an empty note is no row
    revision   INTEGER NOT NULL CHECK (revision >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, work_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX work_notes_recent ON work_notes(profile_id, updated_at DESC);
CREATE INDEX work_notes_work_fk ON work_notes(work_id);

CREATE TABLE bookmarks (
    profile_id   TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    id           TEXT NOT NULL,
    op_id        TEXT NOT NULL,
    unit_id      TEXT NOT NULL REFERENCES units(id),
    work_id      TEXT NOT NULL REFERENCES works(id),             -- denormalized (unit -> track -> work), as reading_state
    locator_json TEXT NOT NULL CHECK (json_valid(locator_json)), -- the progress Locator shape (ARCHITECTURE 8.5)
    sort_key     REAL NOT NULL CHECK (sort_key >= 0 AND sort_key <= 1),   -- position within the unit
    label        TEXT CHECK (label IS NULL OR length(label) <= 120),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    PRIMARY KEY (profile_id, id)
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX bookmarks_op_uq ON bookmarks(profile_id, op_id);
CREATE INDEX bookmarks_unit ON bookmarks(profile_id, unit_id, sort_key);
CREATE INDEX bookmarks_work ON bookmarks(profile_id, work_id);
CREATE INDEX bookmarks_unit_fk ON bookmarks(unit_id);

CREATE TABLE highlights (
    profile_id  TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    id          TEXT NOT NULL,
    op_id       TEXT NOT NULL,
    unit_id     TEXT NOT NULL REFERENCES units(id),
    work_id     TEXT NOT NULL REFERENCES works(id),
    anchor_json TEXT NOT NULL CHECK (json_valid(anchor_json)),   -- epub_text | page_region (plan 4.3)
    sort_key    REAL NOT NULL CHECK (sort_key >= 0 AND sort_key <= 1),
    quote       TEXT CHECK (quote IS NULL OR length(quote) <= 2000),      -- the EPUB text; NULL for page regions
    note        TEXT CHECK (note IS NULL OR length(note) <= 2000),
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (profile_id, id)
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX highlights_op_uq ON highlights(profile_id, op_id);
CREATE INDEX highlights_unit ON highlights(profile_id, unit_id, sort_key);
CREATE INDEX highlights_work ON highlights(profile_id, work_id);
CREATE INDEX highlights_unit_fk ON highlights(unit_id);

-- Reading history: one row per reading session, written only by the history flusher (batched in memory, one
-- background transaction per flush; never a write per page view). Nothing references it, so clearing it deletes
-- nothing else (INV-23).
CREATE TABLE reading_history (
    profile_id     TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    id             TEXT NOT NULL,
    unit_id        TEXT NOT NULL REFERENCES units(id),
    work_id        TEXT NOT NULL REFERENCES works(id),
    started_at     TEXT NOT NULL,
    ended_at       TEXT NOT NULL,
    active_s       INTEGER NOT NULL CHECK (active_s >= 0),
    fraction_start REAL CHECK (fraction_start IS NULL OR (fraction_start >= 0 AND fraction_start <= 1)),
    fraction_end   REAL CHECK (fraction_end IS NULL OR (fraction_end >= 0 AND fraction_end <= 1)),
    completed      INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0,1)),
    PRIMARY KEY (profile_id, id),
    CHECK (ended_at >= started_at)
) STRICT, WITHOUT ROWID;
CREATE INDEX reading_history_recent ON reading_history(profile_id, started_at DESC, id);
CREATE INDEX reading_history_work ON reading_history(profile_id, work_id, started_at DESC);
CREATE INDEX reading_history_unit_fk ON reading_history(unit_id);

-- User corrections to work metadata, per profile. Catalogue writes never touch this table, so a source refresh
-- never overwrites a correction (INV-4); the overlay is applied when a work is served to the profile.
CREATE TABLE work_corrections (
    profile_id        TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    work_id           TEXT NOT NULL REFERENCES works(id),
    title             TEXT CHECK (title IS NULL OR length(trim(title)) BETWEEN 1 AND 300),
    title_key         TEXT,                                      -- normalize_key(title): the shelf filter matches it
    content_type      TEXT CHECK (content_type IS NULL OR content_type IN
                        ('manga','manhwa','manhua','comic','book','novel','paper','other')),
    reading_direction TEXT CHECK (reading_direction IS NULL OR reading_direction IN ('ltr','rtl','vertical')),
    updated_at        TEXT NOT NULL,
    PRIMARY KEY (profile_id, work_id),
    CHECK (title IS NOT NULL OR content_type IS NOT NULL OR reading_direction IS NOT NULL),
    CHECK ((title IS NULL) = (title_key IS NULL))
) STRICT, WITHOUT ROWID;
CREATE INDEX work_corrections_work_fk ON work_corrections(work_id);

CREATE TABLE smart_shelves (                                     -- saved filters (FEAT-ORG-002, LIB-FEATURE-022)
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    id         TEXT NOT NULL,
    op_id      TEXT NOT NULL,
    name       TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 60),
    name_key   TEXT NOT NULL CHECK (length(name_key) >= 1),
    query_json TEXT NOT NULL CHECK (json_valid(query_json)),     -- SmartQuery v1; the definition, never its result
    position   INTEGER NOT NULL CHECK (position >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (profile_id, id)
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX smart_shelves_name_uq ON smart_shelves(profile_id, name_key);
CREATE UNIQUE INDEX smart_shelves_op_uq ON smart_shelves(profile_id, op_id);
CREATE INDEX smart_shelves_order ON smart_shelves(profile_id, position);
