import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  Monitor,
  MonitorCancelled,
  MonitorDefaults,
  MonitorFilesDeleted,
  MonitorLimits,
} from '../../api/types';

const REFRESH_MS = 30_000;

export const isLocked = (error: unknown): boolean =>
  error instanceof ApiError && error.code === 'MONITOR_LOCKED';

/** Reads again while the page is open; stops once the server has locked it. Nothing is kept after leaving. */
export function useMonitor(enabled: boolean) {
  return useQuery({
    queryKey: keys.monitor,
    queryFn: ({ signal }) => api.get<Monitor>('/api/monitor', { signal }),
    enabled,
    gcTime: 0,
    staleTime: 0,
    retry: false,
    refetchInterval: (query) => (query.state.error ? false : REFRESH_MS),
  });
}

/** Every change re-reads the page; if it was refused because the page had locked, that shows the PIN again. */
const reread = (queryClient: QueryClient) => () => queryClient.invalidateQueries({ queryKey: keys.monitor });

export function useUnlockMonitor() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (pin: string) => api.post<void>('/api/monitor/unlock', { pin }),
    gcTime: 0, // the PIN must not outlive the call
    onSuccess: () => queryClient.resetQueries({ queryKey: keys.monitor }),
  });
}

export function useLockMonitor() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<void>('/api/monitor/lock'),
    onSuccess: () => queryClient.resetQueries({ queryKey: keys.monitor }),
  });
}

export function useSaveDefaults() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MonitorDefaults) => api.put<MonitorDefaults>('/api/monitor/defaults', body),
    onSettled: reread(queryClient),
  });
}

export function useSaveLimits(accountId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MonitorLimits) => api.put<MonitorLimits>(`/api/monitor/accounts/${accountId}`, body),
    onSettled: reread(queryClient),
  });
}

export function useCancelDownloads(accountId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<MonitorCancelled>(`/api/monitor/accounts/${accountId}/cancel-downloads`),
    onSettled: reread(queryClient),
  });
}

/** The server deletes a few files per call; this asks until none remain. Resolves to true when all are gone.
 * `accountId` null = files saved by accounts removed since. */
export function useDeleteFiles() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ accountId, files }: { accountId: string | null; files: number }) => {
      const path = accountId === null ? 'deleted-accounts' : `accounts/${accountId}`;
      let deleted = 0;
      for (;;) {
        const step = await api.post<MonitorFilesDeleted>(`/api/monitor/${path}/delete-files`);
        deleted += step.deleted;
        if (step.remaining === 0 || step.deleted === 0) return deleted >= files;
      }
    },
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.monitor }),
        queryClient.invalidateQueries({ queryKey: keys.files.all }),
        queryClient.invalidateQueries({ queryKey: ['track'] }),
      ]),
  });
}
