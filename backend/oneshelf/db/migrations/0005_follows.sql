-- 0005_follows — phase 4: follows, release detection, catalogue trust, notifications.
-- docs/plan/phase-4.md §4.4. Number 0004 belongs to phase 3 (0004_files.sql); merge order is 3 -> 4 -> 5.
-- Per-profile tables (follows, notifications) lead with profile_id and cascade (ARCHITECTURE 5.4); the other
-- four are shared facts about a track and carry no profile column.

-- A profile follows one track (= one work on one source in one language). Unfollow is soft for the undo window
-- (removed_at set; purged after FOLLOW_UNDO_WINDOW_S). download_new is an explicit opt-in (INV-9).
CREATE TABLE follows (
    profile_id   TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    track_id     TEXT NOT NULL REFERENCES tracks(id),
    work_id      TEXT NOT NULL REFERENCES works(id),
    notify       INTEGER NOT NULL DEFAULT 1 CHECK (notify IN (0,1)),
    download_new INTEGER NOT NULL DEFAULT 0 CHECK (download_new IN (0,1)),
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    removed_at   TEXT,
    PRIMARY KEY (profile_id, track_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX follows_track   ON follows(track_id) WHERE removed_at IS NULL;
CREATE INDEX follows_work    ON follows(profile_id, work_id);
CREATE INDEX follows_removed ON follows(removed_at) WHERE removed_at IS NOT NULL;

-- Shared scheduled-check state of a followed track. baseline_at: units first seen at or before it are known
-- (never a release); NULL = no trusted baseline yet (the next check is full and only establishes it).
CREATE TABLE track_watch (
    track_id        TEXT PRIMARY KEY REFERENCES tracks(id),
    baseline_at     TEXT,
    last_check_at   TEXT,
    last_full_at    TEXT,
    next_check_at   TEXT NOT NULL,
    last_result     TEXT CHECK (last_result IS NULL OR last_result IN ('ok','new','suspicious','error','skipped')),
    last_error_code TEXT,
    failures        INTEGER NOT NULL DEFAULT 0 CHECK (failures >= 0),
    updated_at      TEXT NOT NULL
) STRICT;
CREATE INDEX track_watch_due ON track_watch(next_check_at);

-- One detection that found new units on a track; each unit is released at most once, ever.
CREATE TABLE release_batches (
    id          TEXT PRIMARY KEY,
    track_id    TEXT NOT NULL REFERENCES tracks(id),
    detected_at TEXT NOT NULL,
    unit_count  INTEGER NOT NULL CHECK (unit_count >= 1)
) STRICT;
CREATE INDEX release_batches_track ON release_batches(track_id, detected_at);

CREATE TABLE release_units (
    unit_id  TEXT PRIMARY KEY REFERENCES units(id),
    batch_id TEXT NOT NULL REFERENCES release_batches(id),
    track_id TEXT NOT NULL REFERENCES tracks(id)
) STRICT;
CREATE INDEX release_units_batch ON release_units(batch_id);
CREATE INDEX release_units_track ON release_units(track_id);

-- INV-1 "suspicious catalogue" (owned by library, written only by catalog_trust.py): a complete listing that
-- loses >= CATALOG_SUSPICIOUS_MIN_LOST units and >= CATALOG_SUSPICIOUS_MIN_FRACTION of the listed ones, or a
-- partial listing that shares no key with the stored list, is held until a second agreeing check confirms it.
CREATE TABLE catalog_trust (
    track_id           TEXT PRIMARY KEY REFERENCES tracks(id),
    state              TEXT NOT NULL CHECK (state IN ('trusted','suspicious')),
    reason             TEXT CHECK (reason IS NULL OR reason IN ('collapse','disjoint')),
    lost_hash          TEXT,
    lost_count         INTEGER NOT NULL DEFAULT 0 CHECK (lost_count >= 0),
    known_count        INTEGER NOT NULL DEFAULT 0 CHECK (known_count >= 0),
    suspicious_since   TEXT,
    last_suspicious_at TEXT,
    rebased_at         TEXT,
    updated_at         TEXT NOT NULL
) STRICT;

-- A profile's notifications. One per (profile, dedupe_key): 'release:{batch_id}'. Reading or marking a
-- notification never touches reading_state (INV-22).
CREATE TABLE notifications (
    profile_id    TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    id            TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('release')),
    dedupe_key    TEXT NOT NULL,
    work_id       TEXT NOT NULL REFERENCES works(id),
    track_id      TEXT NOT NULL REFERENCES tracks(id),
    batch_id      TEXT REFERENCES release_batches(id),
    unit_ids_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(unit_ids_json)),
    unit_count    INTEGER NOT NULL CHECK (unit_count >= 1),
    created_at    TEXT NOT NULL,
    read_at       TEXT,
    PRIMARY KEY (profile_id, id)
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX notifications_dedupe ON notifications(profile_id, dedupe_key);
CREATE INDEX notifications_recent ON notifications(profile_id, created_at, id);
CREATE INDEX notifications_unread ON notifications(profile_id, work_id) WHERE read_at IS NULL;
