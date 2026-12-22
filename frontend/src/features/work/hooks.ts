import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  Progress,
  Track,
  TrackCreate,
  TrackPreferences,
  TrackPreferencesWrite,
  Unit,
  UnitList,
  WorkDetail,
  WorkLanguages,
  WorkProgress,
} from '../../api/types';
import { CATALOG_POLL_INTERVAL_MS } from '../../lib/readerDefaults';
import { collapseUploads } from './uploads';

/** Set (in the query cache) by Settings when the owner changes a source's access level (E19). Until the next E26 of
 * that source's tracks reports `refreshing: false`, a work page does not show its units: they still carry the old
 * availability. Cleared by `useUnits` once the refresh has finished. */
export const accessChangedKey = (sourceId: string) => ['source-access-changed', sourceId] as const;

export function useWork(workId: string) {
  return useQuery({
    queryKey: keys.work(workId),
    queryFn: ({ signal }) => api.get<WorkDetail>(`/api/works/${workId}`, { signal }),
    refetchInterval: (query) => (query.state.data?.details_pending ? CATALOG_POLL_INTERVAL_MS : false),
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

/** True from the owner's access change (E19) until an E26 answer newer than that change says `refreshing: false`:
 * the units shown before it still carry the old availability. The marker clears itself when that answer is in. */
export function useAwaitingAccessChange(
  sourceId: string | undefined,
  units: { dataUpdatedAt: number; data: UnitList | undefined },
): boolean {
  const queryClient = useQueryClient();
  const changedAt = useQuery({
    queryKey: accessChangedKey(sourceId ?? ''),
    queryFn: () => 0,
    enabled: false,
  }).data;
  const settled =
    changedAt !== undefined && units.dataUpdatedAt >= changedAt && units.data?.catalog.refreshing === false;
  useEffect(() => {
    if (settled && sourceId) queryClient.removeQueries({ queryKey: accessChangedKey(sourceId) });
  }, [settled, sourceId, queryClient]);
  return Boolean(sourceId) && changedAt !== undefined && !settled;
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

/** E44 GET. Only asked for when the track really has two or more groups (the control is hidden otherwise). */
export function useTrackPreferences(trackId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: keys.tracks.preferences(trackId ?? ''),
    queryFn: ({ signal }) => api.get<TrackPreferences>(`/api/tracks/${trackId}/preferences`, { signal }),
    enabled: Boolean(trackId) && enabled,
  });
}

/** E44 PUT: the answer replaces the cached preferences; the unit list is re-read (plan §4.5). */
export function useSaveTrackPreferences(trackId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: TrackPreferencesWrite) =>
      api.put<TrackPreferences>(`/api/tracks/${trackId}/preferences`, body),
    onSuccess: (prefs) => {
      queryClient.setQueryData(keys.tracks.preferences(trackId), prefs);
      return queryClient.invalidateQueries({ queryKey: keys.tracks.units(trackId) });
    },
  });
}

/** What the primary button opens: the chapter in progress (the upload that was opened), the next chapter number
 * once it is read, else the oldest chapter. Among several uploads of one chapter the preferred group's wins,
 * and a finished chapter never "continues" into its own other upload. */
export function pickTarget(
  units: Unit[],
  progress: WorkProgress | undefined,
  preferred: readonly string[] = [],
): { unit: Unit; started: boolean } | null {
  const rows = collapseUploads(units, preferred).filter((r) => isReadable(r.rep));
  if (rows.length === 0) return null;
  const lastId = progress?.last_unit_id;
  const lastRow = lastId
    ? rows.find((r) => r.rep.id === lastId || r.others.some((o) => o.id === lastId))
    : undefined;
  const last = lastRow ? [lastRow.rep, ...lastRow.others].find((u) => u.id === lastId) : undefined;
  if (lastRow && last && isReadable(last)) {
    if (progress?.units[last.id]?.state === 'read') {
      const next = rows.find((r) => r.rep.order > lastRow.rep.order);
      if (next) return { unit: next.rep, started: true };
    }
    return { unit: last, started: true };
  }
  const first = rows[0];
  return first ? { unit: first.rep, started: false } : null;
}
