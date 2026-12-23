-- People make their own accounts (docs/ARCHITECTURE.md 4.6). One column and one index; nothing is rebuilt or deleted.
ALTER TABLE profiles ADD COLUMN self_created INTEGER NOT NULL DEFAULT 0 CHECK (self_created IN (0,1));

-- Two strangers may pick the same display name: refusing it would tell one about the other.
DROP INDEX profiles_name_uq;
CREATE UNIQUE INDEX profiles_name_uq
    ON profiles(CASE WHEN self_created = 1 THEN id ELSE COALESCE(created_by, '') END, lower(name));
