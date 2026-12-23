-- Private households (docs/ARCHITECTURE.md 4.6): each family signs in with its own name and password and sees only
-- its own profiles. Adds tables, columns and indexes only: no table is rebuilt and no row is deleted. The profiles
-- that exist become the first household (the server admin's), which has no password until its manager sets one.
CREATE TABLE households (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 40),
    name_key      TEXT NOT NULL CHECK (length(name_key) >= 1),   -- core.text.normalize_key(name): what sign-in matches
    is_admin      INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0,1)),   -- the household of the server owner
    password_hash TEXT CHECK (password_hash IS NULL OR password_hash LIKE 'scrypt$%'),
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    CHECK (is_admin = 1 OR password_hash IS NOT NULL)            -- only the first household may start without one
) STRICT;
CREATE UNIQUE INDEX households_name_uq ON households(name_key);
CREATE UNIQUE INDEX households_one_admin ON households(is_admin) WHERE is_admin = 1;

CREATE TABLE household_invites (                                 -- one-time links; the code itself is never stored
    id           TEXT PRIMARY KEY,
    code_hash    TEXT NOT NULL UNIQUE,                           -- sha256 hex of the code
    kind         TEXT NOT NULL CHECK (kind IN ('join','reset')),
    household_id TEXT REFERENCES households(id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    CHECK ((kind = 'reset') = (household_id IS NOT NULL))
) STRICT;
CREATE INDEX household_invites_household ON household_invites(household_id);

-- A column added with REFERENCES must default to NULL; the code always sets it, and a NULL household sees nothing.
ALTER TABLE profiles ADD COLUMN household_id TEXT REFERENCES households(id) ON DELETE CASCADE;
ALTER TABLE profiles ADD COLUMN is_manager INTEGER NOT NULL DEFAULT 0 CHECK (is_manager IN (0,1));
ALTER TABLE sessions ADD COLUMN household_id TEXT REFERENCES households(id) ON DELETE CASCADE;
ALTER TABLE file_jobs ADD COLUMN household_id TEXT REFERENCES households(id) ON DELETE SET NULL;

INSERT INTO households(id, name, name_key, is_admin, password_hash, created_at, updated_at)
SELECT lower(hex(randomblob(16))),
       CASE WHEN p.ui_language = 'en' THEN 'Home' ELSE 'البيت' END,
       CASE WHEN p.ui_language = 'en' THEN 'home' ELSE 'البيت' END,
       1, NULL,
       strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
FROM profiles p ORDER BY p.is_owner DESC, p.created_at, p.id LIMIT 1;

UPDATE profiles  SET household_id = (SELECT id FROM households WHERE is_admin = 1), is_manager = is_owner;
UPDATE sessions  SET household_id = (SELECT id FROM households WHERE is_admin = 1);
UPDATE file_jobs SET household_id = (SELECT id FROM households WHERE is_admin = 1);

-- A name is taken only inside its own household; anything else would tell one family about another.
DROP INDEX profiles_name_uq;
CREATE UNIQUE INDEX profiles_name_uq ON profiles(COALESCE(household_id, ''), lower(name));
CREATE UNIQUE INDEX profiles_one_manager ON profiles(household_id) WHERE is_manager = 1;
CREATE INDEX profiles_household ON profiles(household_id);
CREATE INDEX sessions_household ON sessions(household_id);
CREATE INDEX file_jobs_household ON file_jobs(household_id, created_at);
