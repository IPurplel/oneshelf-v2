import { useQuery } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { FollowSummary } from '../../api/types';

/**
 * E67: the profile's unread notification count and the new-chapter count per followed work.
 * One small query shared by the nav badge (P4-7), the shelf/home badges (P4-11) and the work page (P4-10).
 * P4-7's live-event hook invalidates `keys.follows.summary` on `release` / `notifications` events.
 */
export function useFollowSummary() {
  return useQuery({
    queryKey: keys.follows.summary,
    queryFn: ({ signal }) => api.get<FollowSummary>('/api/follows/summary', { signal }),
  });
}

/** New (unread) chapters of one followed work; 0 when there are none or the summary is still loading. */
export function useNewUnits(workId: string): number {
  const summary = useFollowSummary();
  return summary.data?.works.find((w) => w.work_id === workId)?.new_units ?? 0;
}
