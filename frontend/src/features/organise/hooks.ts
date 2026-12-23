import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  CollectionCreate,
  CollectionList,
  CollectionSummary,
  Note,
  NoteWrite,
  TagList,
  WorkAnnotations,
  WorkCorrection,
  WorkCorrectionWrite,
  WorkTags,
} from '../../api/types';
import { uuid } from '../../lib/uuid';

/** One id per user action; reuse it on retry so a replay never makes a second row (plan §0.1). */
export const newOpId = (): string => uuid();

/** E80 with `?work_id=`: every collection with `has_work` for this work. */
export function useWorkCollections(workId: string) {
  return useQuery({
    queryKey: keys.collections.list(workId),
    queryFn: ({ signal }) =>
      api.get<CollectionList>('/api/collections', { query: { work_id: workId }, signal }),
  });
}

/** E83: toggle one membership; invalidates `collections.all` and `smartShelves.all` (§4.6). */
export function useToggleMembership(workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ collectionId, member }: { collectionId: string; member: boolean }) =>
      member
        ? api.put<void>(`/api/collections/${collectionId}/items/${workId}`)
        : api.del(`/api/collections/${collectionId}/items/${workId}`),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.collections.all }),
        queryClient.invalidateQueries({ queryKey: keys.smartShelves.all }),
      ]),
  });
}

/** E80 create then E83 add. The caller keeps `opId` until success, so a retry is a replay. */
export function useCreateAndAdd(workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: { name: string; opId: string }) => {
      const body: CollectionCreate = { op_id: input.opId, name: input.name };
      const made = await api.post<CollectionSummary>('/api/collections', body);
      await api.put<void>(`/api/collections/${made.id}/items/${workId}`);
      return made;
    },
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.collections.all }),
        queryClient.invalidateQueries({ queryKey: keys.smartShelves.all }),
      ]),
  });
}

/** E85 */
export function useAllTags() {
  return useQuery({
    queryKey: keys.tags.list,
    queryFn: ({ signal }) => api.get<TagList>('/api/tags', { signal }),
  });
}

/** E87 */
export function useWorkTags(workId: string) {
  return useQuery({
    queryKey: keys.tags.work(workId),
    queryFn: ({ signal }) => api.get<WorkTags>(`/api/works/${workId}/tags`, { signal }),
  });
}

/** E87 PUT: the complete set by name. */
export function useSetWorkTags(workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    scope: { id: `tags:${workId}` }, // each PUT replaces the set: in order, never side by side
    mutationFn: (names: string[]) => api.put<WorkTags>(`/api/works/${workId}/tags`, { names }),
    onSuccess: (data) => queryClient.setQueryData(keys.tags.work(workId), data),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.tags.all }),
        queryClient.invalidateQueries({ queryKey: keys.smartShelves.all }),
      ]),
  });
}

/** E88 */
export function useNote(workId: string) {
  return useQuery({
    queryKey: keys.note(workId),
    queryFn: ({ signal }) => api.get<Note>(`/api/works/${workId}/note`, { signal }),
  });
}

export const fetchNote = (queryClient: QueryClient, workId: string) =>
  queryClient.fetchQuery({
    queryKey: keys.note(workId),
    queryFn: ({ signal }) => api.get<Note>(`/api/works/${workId}/note`, { signal }),
    staleTime: 0,
  });

/** E88 PUT; invalidates `note(workId)` and `smartShelves.all`. */
export function useSaveNote(workId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: NoteWrite) => api.put<Note>(`/api/works/${workId}/note`, body),
    onSuccess: (data) => queryClient.setQueryData(keys.note(workId), data),
    onSettled: () => queryClient.invalidateQueries({ queryKey: keys.smartShelves.all }),
  });
}

/** E90 */
export function useWorkAnnotations(workId: string) {
  return useQuery({
    queryKey: keys.annotations.work(workId),
    queryFn: ({ signal }) => api.get<WorkAnnotations>(`/api/works/${workId}/annotations`, { signal }),
  });
}

/** E96 GET; only while the correction sheet is open. */
export function useCorrection(workId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.correction(workId),
    queryFn: ({ signal }) => api.get<WorkCorrection>(`/api/works/${workId}/correction`, { signal }),
    enabled,
  });
}

/** Everything a correction changes on screen (plan §4.6). */
function invalidateCorrection(queryClient: QueryClient, workId: string) {
  return Promise.all(
    [
      keys.correction(workId),
      keys.work(workId),
      keys.shelfAll,
      keys.continue,
      ['reader'] as const,
      keys.collections.all,
      keys.smartShelves.all,
      keys.history.all,
    ].map((queryKey) => queryClient.invalidateQueries({ queryKey })),
  );
}

/** E96 PUT and DELETE. */
export function useCorrectionActions(workId: string) {
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: (body: WorkCorrectionWrite) =>
      api.put<WorkCorrection>(`/api/works/${workId}/correction`, body),
    onSettled: () => invalidateCorrection(queryClient, workId),
  });
  const reset = useMutation({
    mutationFn: () => api.del(`/api/works/${workId}/correction`),
    onSettled: () => invalidateCorrection(queryClient, workId),
  });
  return { save, reset };
}
