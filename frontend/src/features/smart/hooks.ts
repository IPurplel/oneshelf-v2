import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  CollectionList,
  SmartQuery,
  SmartShelf,
  SmartShelfCreate,
  SmartShelfItems,
  SmartShelfList,
  SmartShelfPatch,
  SourceList,
  TagList,
} from '../../api/types';
import { uuid } from '../../lib/uuid';

/** The shelf's own debounce for the editor preview (plan P5-10 step 2). */
export const PREVIEW_DEBOUNCE_MS = 300;

export const emptyQuery = (): SmartQuery => ({
  v: 1,
  on_shelf: null,
  states: [],
  favorite: null,
  tags_all: [],
  tags_any: [],
  tags_none: [],
  collections_any: [],
  sources: [],
  content_types: [],
  has_note: null,
  has_annotations: null,
  text: '',
  sort: 'recent',
});

/** A fresh client operation id (8-64 of [A-Za-z0-9_-]) for a create. */
export const newOpId = (): string => uuid();

/** E97 */
export function useSmartShelves() {
  return useQuery({
    queryKey: keys.smartShelves.list,
    queryFn: ({ signal }) => api.get<SmartShelfList>('/api/smart-shelves', { signal }),
  });
}

/** E98 */
export function useSmartShelf(id: string) {
  return useQuery({
    queryKey: keys.smartShelves.detail(id),
    queryFn: ({ signal }) => api.get<SmartShelf>(`/api/smart-shelves/${id}`, { signal }),
  });
}

/** E99 */
export function useSmartItems(id: string) {
  return useQuery({
    queryKey: keys.smartShelves.items(id),
    queryFn: ({ signal }) => api.get<SmartShelfItems>(`/api/smart-shelves/${id}/items`, { signal }),
  });
}

function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return settled;
}

/** E99 preview of an unsaved query; follows the query after a 300 ms pause. Writes nothing on the server. */
export function useSmartPreview(query: SmartQuery, enabled: boolean) {
  const json = useDebounced(JSON.stringify(query), PREVIEW_DEBOUNCE_MS);
  return useQuery({
    queryKey: keys.smartShelves.preview(json),
    queryFn: () => api.post<SmartShelfItems>('/api/smart-shelves/preview', JSON.parse(json)),
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 0,
  });
}

/** Filter choices (E85, E80, sources); fetched only while the editor is open. */
export function useFilterChoices(enabled: boolean) {
  const tags = useQuery({
    queryKey: keys.tags.list,
    queryFn: ({ signal }) => api.get<TagList>('/api/tags', { signal }),
    enabled,
  });
  const collections = useQuery({
    queryKey: keys.collections.list(),
    queryFn: ({ signal }) => api.get<CollectionList>('/api/collections', { signal }),
    enabled,
  });
  const sources = useQuery({
    queryKey: keys.sources,
    queryFn: ({ signal }) => api.get<SourceList>('/api/sources', { signal }),
    enabled,
  });
  return {
    tags: tags.data?.items ?? [],
    collections: collections.data?.items ?? [],
    sources: sources.data?.items ?? [],
  };
}

export function useSmartMutations() {
  const queryClient = useQueryClient();
  const done = () => queryClient.invalidateQueries({ queryKey: keys.smartShelves.all });
  const create = useMutation({
    mutationFn: (body: SmartShelfCreate) => api.post<SmartShelf>('/api/smart-shelves', body),
    onSuccess: done,
  });
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: string; body: SmartShelfPatch }) =>
      api.patch<SmartShelf>(`/api/smart-shelves/${id}`, body),
    onSuccess: done,
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/api/smart-shelves/${id}`),
    onSuccess: done,
  });
  const order = useMutation({
    mutationFn: (ids: string[]) =>
      api.put<SmartShelfList>('/api/smart-shelves/order', { smart_shelf_ids: ids }),
    // also on EDIT_CONFLICT: refetch the list (as collections do)
    onSettled: done,
  });
  return { create, patch, remove, order };
}
