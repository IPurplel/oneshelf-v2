import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  Bookmark,
  BookmarkCreate,
  Highlight,
  HighlightAnchor,
  Locator,
  UnitAnnotations,
} from '../../api/types';

/** One id per user action (API-REL-001): a replay of the same action returns the first row, never a second. */
export function newOpId(): string {
  const c = globalThis.crypto;
  if (c && typeof c.randomUUID === 'function') return c.randomUUID();
  return `op-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

/**
 * The unit's bookmarks and highlights (E89). Loaded lazily: `enabled` flips on only after the first page is
 * on screen, so annotations never delay the page (P-6).
 */
export function useUnitAnnotations(unitId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.annotations.unit(unitId),
    queryFn: () => api.get<UnitAnnotations>(`/api/units/${unitId}/annotations`),
    enabled,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
}

interface Owner {
  unit_id: string;
  work_id: string;
}

export function useAnnotationMutations() {
  const queryClient = useQueryClient();
  const refresh = (row: Owner) =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.annotations.unit(row.unit_id) }),
      queryClient.invalidateQueries({ queryKey: keys.annotations.work(row.work_id) }),
      queryClient.invalidateQueries({ queryKey: keys.smartShelves.all }),
    ]);

  const cache = (unitId: string, edit: (data: UnitAnnotations) => UnitAnnotations) =>
    queryClient.setQueryData<UnitAnnotations>(keys.annotations.unit(unitId), (old) =>
      old ? edit(old) : old,
    );

  const createBookmark = useMutation({
    mutationFn: (v: { unitId: string; locator: Locator; label?: string | null }) => {
      const body: BookmarkCreate = { op_id: newOpId(), locator: v.locator, label: v.label ?? null };
      return api.post<Bookmark>(`/api/units/${v.unitId}/bookmarks`, body);
    },
    onSuccess: (row) => {
      cache(row.unit_id, (d) =>
        d.bookmarks.some((b) => b.id === row.id) ? d : { ...d, bookmarks: [...d.bookmarks, row] },
      );
      return refresh(row);
    },
  });

  const createHighlight = useMutation({
    mutationFn: (v: { unitId: string; anchor: HighlightAnchor; note?: string | null }) =>
      api.post<Highlight>(`/api/units/${v.unitId}/highlights`, {
        op_id: newOpId(),
        anchor: v.anchor,
        note: v.note ?? null,
      }),
    onSuccess: (row) => {
      cache(row.unit_id, (d) =>
        d.highlights.some((h) => h.id === row.id) ? d : { ...d, highlights: [...d.highlights, row] },
      );
      return refresh(row);
    },
  });

  const patchBookmark = useMutation({
    mutationFn: (v: { row: Bookmark; label: string | null }) =>
      api.patch<Bookmark>(`/api/bookmarks/${v.row.id}`, { label: v.label }),
    onSuccess: (_row, v) => refresh(v.row),
  });
  const deleteBookmark = useMutation({
    mutationFn: (row: Bookmark) => api.del(`/api/bookmarks/${row.id}`),
    onSuccess: (_r, row) => {
      cache(row.unit_id, (d) => ({ ...d, bookmarks: d.bookmarks.filter((b) => b.id !== row.id) }));
      return refresh(row);
    },
  });
  const patchHighlight = useMutation({
    mutationFn: (v: { row: Highlight; note: string | null }) =>
      api.patch<Highlight>(`/api/highlights/${v.row.id}`, { note: v.note }),
    onSuccess: (_row, v) => refresh(v.row),
  });
  const deleteHighlight = useMutation({
    mutationFn: (row: Highlight) => api.del(`/api/highlights/${row.id}`),
    onSuccess: (_r, row) => {
      cache(row.unit_id, (d) => ({ ...d, highlights: d.highlights.filter((h) => h.id !== row.id) }));
      return refresh(row);
    },
  });

  const all = [
    createBookmark,
    createHighlight,
    patchBookmark,
    deleteBookmark,
    patchHighlight,
    deleteHighlight,
  ];
  const failed = all.find((m) => m.isError);
  return {
    createBookmark,
    createHighlight,
    patchBookmark,
    deleteBookmark,
    patchHighlight,
    deleteHighlight,
    error: failed?.error ?? null,
    reset: () => {
      for (const m of all) m.reset();
    },
  };
}
export type AnnotationMutations = ReturnType<typeof useAnnotationMutations>;
