import type { BackupList, FilesSettings, StorageStatus } from '../../api/types';

export const filesSettings = (over: Partial<FilesSettings> = {}): FilesSettings => ({
  backup_enabled: true,
  backup_time: '04:30',
  keep_daily: 7,
  keep_weekly: 4,
  downloads_paused: false,
  content_min_free_gib: 20,
  source_downloads: { mangadex: true, noorbook: false },
  ...over,
});

const GiB = 1024 ** 3;
export const storageStatus = (over: Partial<StorageStatus> = {}): StorageStatus => ({
  roots: [
    { kind: 'data', state: 'ok', free_bytes: 310 * GiB, total_bytes: 466 * GiB },
    { kind: 'cache', state: 'ok', free_bytes: 280 * GiB, total_bytes: 466 * GiB },
    { kind: 'content', state: 'ok', free_bytes: 640 * GiB, total_bytes: 931 * GiB },
    { kind: 'backup', state: 'ok', free_bytes: 640 * GiB, total_bytes: 931 * GiB },
  ],
  content_files: 42,
  content_bytes: 12 * GiB,
  strays: 0,
  ...over,
});

export const backupList = (over: Partial<BackupList> = {}): BackupList => ({
  items: [
    {
      name: 'oneshelf-2026-12-18',
      created_at: '2026-12-18T04:30:00Z',
      size_bytes: 48 * 1024 * 1024,
      schema_version: 4,
      verified: true,
    },
    {
      name: 'oneshelf-2026-12-17',
      created_at: '2026-12-17T04:30:00Z',
      size_bytes: 47 * 1024 * 1024,
      schema_version: 4,
      verified: false,
    },
  ],
  running: false,
  last_error_code: null,
  next_run_at: '2026-12-19T04:30:00Z',
  location_state: 'ok',
  ...over,
});
