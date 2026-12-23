import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { HistoryPage, HistorySettings, ReadingStats, StatsRange } from '../../api/types';

/** E94 */
export function useStats(range: StatsRange, tz: string) {
  return useQuery({
    queryKey: keys.history.stats(range, tz),
    queryFn: ({ signal }) => api.get<ReadingStats>('/api/history/stats', { query: { range, tz }, signal }),
  });
}

/** E93, keyset-paged with `next_before`. */
export function useHistoryList() {
  return useInfiniteQuery({
    queryKey: keys.history.list,
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      api.get<HistoryPage>('/api/history', { query: { before: pageParam }, signal }),
    getNextPageParam: (last) => last.next_before ?? undefined,
  });
}

/** E95 */
export function useHistorySettings() {
  return useQuery({
    queryKey: keys.history.settings,
    queryFn: ({ signal }) => api.get<HistorySettings>('/api/history/settings', { signal }),
  });
}

/** Every history write invalidates `history.all` (plan §4.6). */
export function useHistoryActions() {
  const queryClient = useQueryClient();
  const done = () => queryClient.invalidateQueries({ queryKey: keys.history.all });
  const setEnabled = useMutation({
    mutationFn: (enabled: boolean) => api.put<HistorySettings>('/api/history/settings', { enabled }),
    onSuccess: done,
  });
  const removeEntries = useMutation({
    // a row can stand for several sessions of one day; whatever was removed must leave the screen
    mutationFn: async (ids: string[]) => {
      for (const id of ids) await api.del(`/api/history/${id}`);
    },
    onSettled: done,
  });
  const removeWork = useMutation({
    mutationFn: (workId: string) => api.del(`/api/history?work_id=${encodeURIComponent(workId)}`),
    onSuccess: done,
  });
  const clearAll = useMutation({
    mutationFn: () => api.del('/api/history'),
    onSuccess: done,
  });
  return { setEnabled, removeEntries, removeWork, clearAll };
}
