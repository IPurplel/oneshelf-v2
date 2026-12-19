import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { ShelfEntry, ShelfEntryState, ShelfPatch } from '../../api/types';

/** E14 */
export function useShelfEntry(workId: string) {
  return useQuery({
    queryKey: keys.shelfEntry(workId),
    queryFn: ({ signal }) => api.get<ShelfEntryState>(`/api/shelf/${workId}`, { signal }),
  });
}

/** Add (E15), patch (E16) and remove (E17). Every one invalidates `shelfAll` and `continue` (plan §5.3). */
export function useShelfActions(workId: string) {
  const queryClient = useQueryClient();
  const done = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.shelfAll }),
      queryClient.invalidateQueries({ queryKey: keys.continue }),
    ]);
  const add = useMutation({
    mutationFn: () => api.put<ShelfEntry>(`/api/shelf/${workId}`, {}),
    onSuccess: done,
  });
  const patch = useMutation({
    mutationFn: (body: ShelfPatch) => api.patch<ShelfEntry>(`/api/shelf/${workId}`, body),
    onSuccess: done,
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/api/shelf/${workId}`),
    onSuccess: done,
  });
  return { add, patch, remove };
}
