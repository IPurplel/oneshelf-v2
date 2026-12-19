import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, api } from '../../api/client';
import { keys } from '../../api/keys';
import type { BackupList, FilesSettings, RootKind, StorageRoot, StorageStatus } from '../../api/types';

/** E50 (owner). */
export function useStorage() {
  return useQuery({
    queryKey: keys.storage,
    queryFn: ({ signal }) => api.get<StorageStatus>('/api/storage', { signal }),
  });
}

/** E51: a root that came back, or a new empty disk, is adopted. Storage and the backup list both show root state. */
export function useAdoptRoot() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (kind: RootKind) => api.post<StorageRoot>(`/api/storage/${kind}/adopt`),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.storage }),
        queryClient.invalidateQueries({ queryKey: keys.backups }),
        queryClient.invalidateQueries({ queryKey: keys.files.all }),
      ]),
  });
}

/** E55 GET (owner). */
export function useFilesSettings() {
  return useQuery({
    queryKey: keys.filesSettings,
    queryFn: ({ signal }) => api.get<FilesSettings>('/api/settings/files', { signal }),
  });
}

/** E55 PUT replaces the whole object, so callers pass the current settings with one change. A changed per-source
 * policy also changes `SourceInfo.downloads`, and a pause changes what the downloads screen shows. */
export function useSaveFilesSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: FilesSettings) => api.put<FilesSettings>('/api/settings/files', body),
    onSuccess: (saved) => {
      queryClient.setQueryData(keys.filesSettings, saved);
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.sources }),
        queryClient.invalidateQueries({ queryKey: ['files', 'jobs'] }),
        queryClient.invalidateQueries({ queryKey: keys.backups }),
      ]);
    },
  });
}

const POLL_MS = 2000;

/** E56 GET; re-read every 2 s only while a backup runs. */
export function useBackups() {
  return useQuery({
    queryKey: keys.backups,
    queryFn: ({ signal }) => api.get<BackupList>('/api/backups', { signal }),
    refetchInterval: (query) => (query.state.data?.running ? POLL_MS : false),
  });
}

/** E56 POST. BACKUP_RUNNING (409) means one is already running: that is the state the user asked for, not an error. */
export function useRunBackup() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        await api.post<BackupList>('/api/backups');
      } catch (error) {
        if (!(error instanceof ApiError && error.code === 'BACKUP_RUNNING')) throw error;
      }
    },
    // a first backup adopts the backup root, so the storage list changes too
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.backups }),
        queryClient.invalidateQueries({ queryKey: keys.storage }),
      ]),
  });
}
