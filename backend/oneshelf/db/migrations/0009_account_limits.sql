-- Limits per account and who each saved file counts against (docs/ARCHITECTURE.md 4.7). Two new tables only: nothing
-- existing is changed. An "account" here is someone the owner added or who signed up; the people they added share it.
CREATE TABLE account_limits (                      -- no row = the owner's defaults (household_settings 'account_limits')
    profile_id        TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
    storage_gib       INTEGER CHECK (storage_gib IS NULL OR storage_gib >= 0),             -- NULL = the default
    downloads_per_day INTEGER CHECK (downloads_per_day IS NULL OR downloads_per_day >= 0), -- NULL = the default
    downloads_blocked INTEGER NOT NULL DEFAULT 0 CHECK (downloads_blocked IN (0,1)),
    suspended         INTEGER NOT NULL DEFAULT 0 CHECK (suspended IN (0,1)),
    updated_at        TEXT NOT NULL
) STRICT;

-- One row per downloaded file. account_id NULL = the account was deleted; its files still take up the shared space.
CREATE TABLE download_accounts (
    unit_id    TEXT PRIMARY KEY REFERENCES local_files(unit_id) ON DELETE CASCADE,
    account_id TEXT REFERENCES profiles(id) ON DELETE SET NULL
) STRICT;
CREATE INDEX download_accounts_account ON download_accounts(account_id);

-- Files saved before this: known only while their finished job is still listed (7 days). The rest count for nobody.
INSERT OR IGNORE INTO download_accounts(unit_id, account_id)
SELECT l.unit_id, COALESCE(p.created_by, p.id)
FROM local_files l
JOIN file_jobs j ON j.unit_id = l.unit_id AND j.kind = 'download' AND j.state = 'done'
JOIN profiles p ON p.id = j.requested_by
WHERE l.origin = 'download'
ORDER BY j.updated_at DESC;
