import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { BookManifest, BookPreparing, PageList, ReaderContext } from '../../api/types';

export const fetchContext = (unitId: string) => api.get<ReaderContext>(`/api/reader/units/${unitId}`);

/** Fresh for this long: the work page's warm-up, the reader route and the next-chapter peek share one cache entry. */
export const READER_CONTEXT_STALE_MS = 60_000;
export const readerContextQuery = (unitId: string) => ({
  queryKey: keys.reader(unitId),
  queryFn: () => fetchContext(unitId),
  staleTime: READER_CONTEXT_STALE_MS,
});
export const fetchPages = (unitId: string) =>
  api.get<PageList | BookPreparing>(`/api/reader/units/${unitId}/pages`);
export const fetchBook = (unitId: string) =>
  api.get<BookManifest | BookPreparing>(`/api/reader/units/${unitId}/book`);

/** phase-1 amendment A3: `api.get` hides the HTTP status, so a 202 is told apart by its body. */
export function isPreparing(value: unknown): value is BookPreparing {
  return (
    typeof value === 'object' && value !== null && (value as { status?: unknown }).status === 'preparing'
  );
}
