-- Phase 2: a profile's preferred scanlation groups per track (MangaDex duplicate uploads of one chapter).
-- Per-profile table: every statement names profile_id (ARCHITECTURE 5.4); deleting a profile removes its rows.
CREATE TABLE track_preferences (
    profile_id            TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    track_id              TEXT NOT NULL REFERENCES tracks(id),
    preferred_groups_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(preferred_groups_json)),
    updated_at            TEXT NOT NULL,
    PRIMARY KEY (profile_id, track_id)
) STRICT, WITHOUT ROWID;
