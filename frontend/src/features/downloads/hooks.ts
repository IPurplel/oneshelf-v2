import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { DownloadRequest, DownloadResult, FileJob, FileJobList, FilesSettings } from '../../api/types';

/** The poll interval of the active list (API-ASYNC-006): only while something is active. */
export const JOBS_POLL_MS = 2000;

/** E46. The active list re-polls every 2 s while it holds a job and not at all otherwise; the finished list is
 * refetched when it is invalidated (after a mutation) only. */
export function useFileJobs(scope: 'active' | 'finished', enabled = true) {
  return useQuery({
    queryKey: keys.files.jobs(scope),
    queryFn: ({ signal }) => api.get<FileJobList>('/api/files/jobs', { query: { scope }, signal }),
    enabled,
    refetchInterval: (query) => (scope === 'active' && query.state.data?.jobs.length ? JOBS_POLL_MS : false),
  });
}

/** E47/E48/E49 all end the same way: both lists and the unit states of the affected tracks are stale. */
export function useInvalidateJobs() {
  const queryClient = useQueryClient();
  return (trackIds: string[] = []) =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.files.all }),
      ...trackIds.map((id) => queryClient.invalidateQueries({ queryKey: keys.tracks.units(id) })),
      ...(trackIds.length === 0 ? [queryClient.invalidateQueries({ queryKey: ['track'] })] : []),
    ]);
}

export function useCancelJob() {
  const done = useInvalidateJobs();
  return useMutation({
    mutationFn: (id: string) => api.post<FileJob>(`/api/files/jobs/${id}/cancel`),
    onSuccess: () => done(),
  });
}

export function useRetryJob() {
  const done = useInvalidateJobs();
  return useMutation({
    mutationFn: (id: string) => api.post<FileJob>(`/api/files/jobs/${id}/retry`),
    onSuccess: () => done(),
  });
}

/** E47 */
export function useRequestDownload(trackId: string) {
  const done = useInvalidateJobs();
  return useMutation({
    mutationFn: (body: DownloadRequest) => api.post<DownloadResult>('/api/files/downloads', body),
    onSuccess: () => done([trackId]),
  });
}

/** Owner only: E55 GET then PUT with `downloads_paused` false (the PUT takes the whole object). */
export function useResumeDownloads() {
  const done = useInvalidateJobs();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const current = await api.get<FilesSettings>('/api/settings/files');
      return api.put<FilesSettings>('/api/settings/files', { ...current, downloads_paused: false });
    },
    onSuccess: async (settings) => {
      queryClient.setQueryData(keys.filesSettings, settings);
      await done();
    },
  });
}

/** E52 (one unit) */
export function useDeleteUnitFile(trackId: string, workId: string, gone = false) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (unitId: string) => api.del(`/api/files/units/${unitId}`),
    onSuccess: () => invalidateAfterDelete(queryClient, workId, gone, [keys.tracks.units(trackId)]),
  });
}

/** When the delete also removes the work (the last file of an imported one) the work and its units now answer
 * 404: mark them stale without refetching, so the page can leave quietly (review S6). */
function invalidateAfterDelete(
  queryClient: ReturnType<typeof useQueryClient>,
  workId: string,
  gone: boolean,
  extra: readonly (readonly unknown[])[],
) {
  const refetchType = gone ? ('none' as const) : ('active' as const);
  return Promise.all([
    ...extra.map((queryKey) => queryClient.invalidateQueries({ queryKey, refetchType })),
    queryClient.invalidateQueries({ queryKey: keys.work(workId), refetchType }),
    queryClient.invalidateQueries({ queryKey: keys.storage }),
    ...(gone ? [queryClient.invalidateQueries({ queryKey: keys.shelfAll })] : []),
  ]);
}

/** E53 (every file of a work) */
export function useDeleteWorkFiles(workId: string, gone = false) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.del(`/api/files/works/${workId}`),
    onSuccess: () => invalidateAfterDelete(queryClient, workId, gone, [['track']]),
  });
}

export const isActiveState = (state: FileJob['state']): boolean =>
  state === 'queued' || state === 'running' || state === 'waiting';

/** 0..1 when the job reports a total, else null (indeterminate). Pages first, bytes second. */
export function jobFraction(job: FileJob): number | null {
  if (job.pages_total) return Math.min(1, (job.pages_done ?? 0) / job.pages_total);
  if (job.total_bytes) return Math.min(1, (job.received_bytes ?? 0) / job.total_bytes);
  return null;
}
