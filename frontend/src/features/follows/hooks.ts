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
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.follows.summary }),
  });
}
