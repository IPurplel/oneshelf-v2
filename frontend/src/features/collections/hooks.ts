import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  CollectionCreate,
  CollectionDetail,
  CollectionItemsOrder,
  CollectionList,
  CollectionOrder,
  CollectionPatch,
  CollectionSummary,
} from '../../api/types';
import { uuid } from '../../lib/uuid';

/** A fresh operation id for one user action; reuse it on retry (API-REL-001). */
export const newOpId = (): string => uuid();

/** E80 */
export function useCollections() {
  return useQuery({
    queryKey: keys.collections.list(),
    queryFn: ({ signal }) => api.get<CollectionList>('/api/collections', { signal }),
  });
}

/** E81 */
export function useCollection(collectionId: string) {
  return useQuery({
    queryKey: keys.collections.detail(collectionId),
    queryFn: ({ signal }) => api.get<CollectionDetail>(`/api/collections/${collectionId}`, { signal }),
  });
}

/** Create (E80), rename (E81), delete (E81), order (E82). Each invalidates `collections.all` (plan §4.6). */
export function useCollectionActions() {
  const queryClient = useQueryClient();
  const done = () => queryClient.invalidateQueries({ queryKey: keys.collections.all });
  const create = useMutation({
    mutationFn: (body: CollectionCreate) => api.post<CollectionSummary>('/api/collections', body),
    onSuccess: done,
  });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: CollectionPatch }) =>
      api.patch<CollectionSummary>(`/api/collections/${id}`, body),
    onSuccess: done,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/api/collections/${id}`),
    onSuccess: done,
  });
  // A stale order (EDIT_CONFLICT) refetches whatever happened.
  const order = useMutation({
    mutationFn: (body: CollectionOrder) => api.put<CollectionList>('/api/collections/order', body),
    onSettled: done,
  });
  return { create, patch, remove, order };
}

/** Item remove (E83) and order (E84). Each invalidates `collections.all` and `smartShelves.all` (plan §4.6). */
export function useCollectionItemActions(collectionId: string) {
  const queryClient = useQueryClient();
  const done = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.collections.all }),
      queryClient.invalidateQueries({ queryKey: keys.smartShelves.all }),
    ]);
  const remove = useMutation({
    mutationFn: (workId: string) => api.del(`/api/collections/${collectionId}/items/${workId}`),
    onSuccess: done,
  });
  const order = useMutation({
    mutationFn: (body: CollectionItemsOrder) =>
      api.put<CollectionDetail>(`/api/collections/${collectionId}/items/order`, body),
    onSettled: done,
  });
  return { remove, order };
}
