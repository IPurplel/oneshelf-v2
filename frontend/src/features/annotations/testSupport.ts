import type { Bookmark, Highlight, HighlightAnchor, Locator, UnitAnnotations } from '../../api/types';
import type { MockRoute } from '../../test';

/** An in-memory server for the annotation endpoints, so reader tests can post and read back. */
export function annotationServer(
  unitId = 'u1',
  seed: { bookmarks?: Bookmark[]; highlights?: Highlight[] } = {},
) {
  const state = { bookmarks: [...(seed.bookmarks ?? [])], highlights: [...(seed.highlights ?? [])] };
  const posted: { kind: 'bookmark' | 'highlight'; body: Record<string, unknown> }[] = [];
  let n = 0;
  const now = '2026-12-20T10:00:00Z';
  const routes: MockRoute[] = [
    {
      method: 'GET',
      path: `/api/units/${unitId}/annotations`,
      handler: () => ({
        body: {
          unit_id: unitId,
          bookmarks: state.bookmarks,
          highlights: state.highlights,
        } satisfies UnitAnnotations,
      }),
    },
    {
      method: 'POST',
      path: `/api/units/${unitId}/bookmarks`,
      handler: ({ body }) => {
        posted.push({ kind: 'bookmark', body: body as Record<string, unknown> });
        const b = body as { locator: Locator; label?: string | null };
        const row: Bookmark = {
          id: `b${++n}`,
          unit_id: unitId,
          work_id: 'w1',
          locator: b.locator,
          label: b.label ?? null,
          created_at: now,
          updated_at: now,
        };
        state.bookmarks.push(row);
        return { status: 201, body: row };
      },
    },
    {
      method: 'POST',
      path: `/api/units/${unitId}/highlights`,
      handler: ({ body }) => {
        posted.push({ kind: 'highlight', body: body as Record<string, unknown> });
        const b = body as { anchor: HighlightAnchor; note?: string | null };
        const row: Highlight = {
          id: `h${++n}`,
          unit_id: unitId,
          work_id: 'w1',
          anchor: b.anchor,
          note: b.note ?? null,
          created_at: now,
          updated_at: now,
        };
        state.highlights.push(row);
        return { status: 201, body: row };
      },
    },
    {
      method: 'DELETE',
      path: /^\/api\/bookmarks\/[^/]+$/,
      handler: ({ url }) => {
        const id = url.pathname.split('/').pop();
        state.bookmarks = state.bookmarks.filter((b) => b.id !== id);
        return { status: 204 };
      },
    },
    {
      method: 'DELETE',
      path: /^\/api\/highlights\/[^/]+$/,
      handler: ({ url }) => {
        const id = url.pathname.split('/').pop();
        state.highlights = state.highlights.filter((h) => h.id !== id);
        return { status: 204 };
      },
    },
    {
      method: 'PATCH',
      path: /^\/api\/highlights\/[^/]+$/,
      handler: ({ url, body }) => {
        const id = url.pathname.split('/').pop();
        const row = state.highlights.find((h) => h.id === id);
        if (row) row.note = (body as { note: string | null }).note;
        return { body: row };
      },
    },
    {
      method: 'PATCH',
      path: /^\/api\/bookmarks\/[^/]+$/,
      handler: ({ url, body }) => {
        const id = url.pathname.split('/').pop();
        const row = state.bookmarks.find((b) => b.id === id);
        if (row) row.label = (body as { label: string | null }).label;
        return { body: row };
      },
    },
  ];
  return { routes, state, posted };
}

export const bookmarkRow = (id: string, locator: Locator, label: string | null = null): Bookmark => ({
  id,
  unit_id: 'u1',
  work_id: 'w1',
  locator,
  label,
  created_at: '2026-12-20T10:00:00Z',
  updated_at: '2026-12-20T10:00:00Z',
});

export const highlightRow = (id: string, anchor: HighlightAnchor, note: string | null = null): Highlight => ({
  id,
  unit_id: 'u1',
  work_id: 'w1',
  anchor,
  note,
  created_at: '2026-12-20T10:00:00Z',
  updated_at: '2026-12-20T10:00:00Z',
});
