-- An account per person (docs/ARCHITECTURE.md 4.6). Adds columns, one table and indexes only: no table is rebuilt and
-- no row is deleted. Nothing changes for anyone until the owner sets a password: until then the picker works as before.
ALTER TABLE profiles ADD COLUMN username TEXT;
ALTER TABLE profiles ADD COLUMN username_key TEXT;                 -- profiles.accounts.username_key: what sign-in matches
ALTER TABLE profiles ADD COLUMN password_hash TEXT CHECK (password_hash IS NULL OR password_hash LIKE 'scrypt$%');
ALTER TABLE profiles ADD COLUMN password_temp INTEGER NOT NULL DEFAULT 0 CHECK (password_temp IN (0,1));   -- set by someone else
ALTER TABLE profiles ADD COLUMN can_add_people INTEGER NOT NULL DEFAULT 0 CHECK (can_add_people IN (0,1));
-- NULL = added by the server owner (every profile that exists today). Deleting a person deletes the people they added.
ALTER TABLE profiles ADD COLUMN created_by TEXT REFERENCES profiles(id) ON DELETE CASCADE;

CREATE UNIQUE INDEX profiles_username_uq ON profiles(username_key) WHERE username_key IS NOT NULL;
CREATE INDEX profiles_created_by ON profiles(created_by);
-- A display name is taken only among the people one person added; anything wider would tell one family about another.
DROP INDEX profiles_name_uq;
CREATE UNIQUE INDEX profiles_name_uq ON profiles(COALESCE(created_by, ''), lower(name));

CREATE TABLE device_accounts (                                     -- who has signed in on this browser: its picker
    token_hash TEXT NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE ON UPDATE CASCADE,
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    added_at   TEXT NOT NULL,
    PRIMARY KEY (token_hash, profile_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX device_accounts_profile ON device_accounts(profile_id);
INSERT INTO device_accounts(token_hash, profile_id, added_at)
SELECT token_hash, profile_id, last_seen_at FROM sessions WHERE profile_id IS NOT NULL;
