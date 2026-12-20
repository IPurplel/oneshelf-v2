import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { FollowItem, FollowWrite, NotificationsReadResult, WorkFollows } from '../../api/types';

/** E61: one entry per visible track of the work. */
export function useWorkFollows(workId: string) {
  return useQuery({
    queryKey: keys.follows.work(workId),
    queryFn: ({ signal }) => api.get<WorkFollows>(`/api/works/${workId}/follows`, { signal }),
  });
}

/** E62 create/update, E63 unfollow, E64 undo. Each refreshes everything under `keys.follows.all`. */
export function useFollowActions(trackId: string) {
  const queryClient = useQueryClient();
  const refresh = () => queryClient.invalidateQueries({ queryKey: keys.follows.all });
  return {
    write: useMutation({
      mutationFn: (body: FollowWrite) => api.put<FollowItem>(`/api/follows/${trackId}`, body),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: () => api.del(`/api/follows/${trackId}`),
      onSuccess: refresh,
    }),
    restore: useMutation({
      mutationFn: () => api.post<FollowItem>(`/api/follows/${trackId}/restore`),
      onSuccess: refresh,
    }),
  };
}

/** E66 `{work_id}` (O-26): opening the work page marks its notifications read. An explicit POST, not a read side effect. */
export function useMarkWorkNotificationsRead(workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<NotificationsReadResult>('/api/notifications/read', { work_id: workId }),
    // Inbox and Following list (E60 `new_units`) go stale; E61 is left alone so the page being read keeps its
    // "new chapters" links for this visit (O-26).
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.follows.summary }),
        queryClient.invalidateQueries({ queryKey: keys.follows.list }),
        queryClient.invalidateQueries({ queryKey: keys.notifications.all }),
      ]),
  });
}
