-- Phase 3: files (docs/plan/phase-3.md 4.2). Permanent downloads and imports on the content disk, the commit
-- journal, the download/import job queue and owner-written household settings.
-- None of these is a per-profile table. file_jobs is household-wide with requester attribution: member queries
-- filter requested_by (P-1). Paths are relative to a storage root, never absolute (DB-STORAGE-007).
CREATE TABLE storage_roots (
    kind       TEXT PRIMARY KEY CHECK (kind IN ('data','cache','content','backup')),
    root_id    TEXT NOT NULL,                       -- the UUID written in that root's marker file
    adopted_at TEXT NOT NULL
) STRICT;

CREATE TABLE local_files (
    unit_id    TEXT PRIMARY KEY REFERENCES units(id),
    rel_path   TEXT NOT NULL UNIQUE,                -- relative to the content root; never absolute
    format     TEXT NOT NULL CHECK (format IN ('cbz','epub','pdf')),
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0),
    sha256     TEXT NOT NULL CHECK (length(sha256) = 64),
    page_count INTEGER CHECK (page_count IS NULL OR page_count > 0),
    meta_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(meta_json)),   -- cbz: {"pages": [member names]}
    origin     TEXT NOT NULL CHECK (origin IN ('download','import')),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE file_ops (                             -- the commit journal (ARCHITECTURE 8.7)
    id          TEXT PRIMARY KEY,
    op          TEXT NOT NULL CHECK (op IN ('add','delete')),
    unit_id     TEXT NOT NULL,
    rel_path    TEXT NOT NULL,
    staged_path TEXT,                               -- relative to the content root; 'add' only
    entry_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(entry_json)),   -- the local_files row to write
    created_at  TEXT NOT NULL
) STRICT;

CREATE TABLE file_jobs (
    id              TEXT PRIMARY KEY,
    kind            TEXT NOT NULL CHECK (kind IN ('download','import')),
    unit_id         TEXT REFERENCES units(id),      -- import: set when committed
    requested_by    TEXT REFERENCES profiles(id) ON DELETE SET NULL,
    state           TEXT NOT NULL CHECK (state IN ('queued','running','waiting','done','failed','cancelled')),
    wait_reason     TEXT CHECK (wait_reason IS NULL OR wait_reason IN
                      ('backoff','preempted','storage','space','paused','source_disabled')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT,
    error_code      TEXT,
    import_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(import_json)),   -- name, type, direction, language, work_id
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
) STRICT;
CREATE UNIQUE INDEX file_jobs_one_active ON file_jobs(unit_id)
    WHERE kind = 'download' AND state IN ('queued','running','waiting');
CREATE INDEX file_jobs_state ON file_jobs(state, created_at);
CREATE INDEX file_jobs_requester ON file_jobs(requested_by, created_at);

CREATE TABLE household_settings (                   -- owner-written household settings (E55)
    key        TEXT PRIMARY KEY,
    value_json TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at TEXT NOT NULL
) STRICT;
