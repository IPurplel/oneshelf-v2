import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  Progress,
  Track,
  TrackCreate,
  Unit,
  UnitList,
  WorkDetail,
  WorkLanguages,
  WorkProgress,
} from '../../api/types';
import { CATALOG_POLL_INTERVAL_MS } from '../../lib/readerDefaults';

export function useWork(workId: string) {
  return useQuery({
    queryKey: keys.work(workId),
    queryFn: ({ signal }) => api.get<WorkDetail>(`/api/works/${workId}`, { signal }),
  });
}

/** E26. While the catalogue is still arriving (3asq) the list is re-polled every CATALOG_POLL_INTERVAL_MS;
 * the interval stops by itself when `refreshing` turns false, and with the component (TanStack Query). */
export function useUnits(trackId: string | undefined) {
  return useQuery({
    queryKey: keys.units(trackId ?? ''),
    queryFn: ({ signal }) => api.get<UnitList>(`/api/tracks/${trackId}/units`, { signal }),
    enabled: Boolean(trackId),
    refetchInterval: (query) => (query.state.data?.catalog.refreshing ? CATALOG_POLL_INTERVAL_MS : false),
  });
}

export function useWorkProgress(workId: string) {
  return useQuery({
    queryKey: keys.progressWork(workId),
    queryFn: ({ signal }) => api.get<WorkProgress>(`/api/progress/works/${workId}`, { signal }),
  });
}

/** E37: an explicit user action, no CAS. */
export function useMarkRead(workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ unitId, read }: { unitId: string; read: boolean }) =>
      api.post<Progress>(`/api/progress/units/${unitId}/read`, { read }),
    onSuccess: (progress, { unitId }) => {
      queryClient.setQueryData(keys.progressUnit(unitId), progress);
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.progressWork(workId) }),
        queryClient.invalidateQueries({ queryKey: keys.continue }),
        queryClient.invalidateQueries({ queryKey: keys.shelfAll }),
      ]);
    },
  });
}

/** E27 */
export function useRefreshTrack(trackId: string, workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<UnitList>(`/api/tracks/${trackId}/refresh`),
    onSuccess: (list) => {
      queryClient.setQueryData(keys.units(trackId), list);
      return queryClient.invalidateQueries({ queryKey: keys.work(workId) });
    },
  });
}

/** E24 (only while the sheet is open) */
export function useWorkLanguages(workId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.workLanguages(workId),
    queryFn: ({ signal }) => api.get<WorkLanguages>(`/api/works/${workId}/languages`, { signal }),
    enabled,
  });
}

/** E25 */
export function useAddTrack(workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: TrackCreate) => api.post<Track>(`/api/works/${workId}/tracks`, body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.work(workId) }),
  });
}

export const isReadable = (u: Unit): boolean =>
  u.availability !== 'unavailable' && u.availability !== 'external' && !u.missing;

/** What the primary button opens: the saved chapter, the next one once it is read, else the oldest readable. */
export function pickTarget(
  units: Unit[],
  progress: WorkProgress | undefined,
): { unit: Unit; started: boolean } | null {
  const ordered = [...units].sort((a, b) => a.order - b.order).filter(isReadable);
  if (ordered.length === 0) return null;
  const lastId = progress?.last_unit_id;
  const last = lastId ? ordered.find((u) => u.id === lastId) : undefined;
  if (last) {
    if (progress?.units[last.id]?.state === 'read') {
      const next = ordered.find((u) => u.order > last.order);
      if (next) return { unit: next, started: true };
    }
    return { unit: last, started: true };
  }
  const first = ordered[0];
  return first ? { unit: first, started: false } : null;
}
