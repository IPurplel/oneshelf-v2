import { useQuery } from '@tanstack/react-query';
import { ApiError } from '../../api/client';
import { isPreparing } from './readerApi';

const POLL_FIRST_MS = 100;
const POLL_MAX_MS = 1000;
const POLL_ERROR_MAX_MS = 10_000;

/**
 * E30/E32: asks again while the server answers `preparing`, then keeps the answer. A small book is ready within a
 * few hundred ms, so the first questions come quickly; the wait doubles up to one second for a long download. After
 * an error it starts at that second and goes on doubling, and is never shorter than the server's `retry_after`.
 */
export function useBookResource<T>(queryKey: readonly unknown[], fetcher: () => Promise<T>) {
  return useQuery({
    queryKey,
    queryFn: fetcher,
    staleTime: (query) => (isPreparing(query.state.data) ? 0 : 5 * 60_000),
    refetchOnWindowFocus: false,
    refetchInterval: ({ state }) => {
      if (!isPreparing(state.data)) return false; // an error keeps the last answer
      if (state.status !== 'error')
        return Math.min(POLL_MAX_MS, POLL_FIRST_MS * 2 ** (state.dataUpdateCount - 1));
      const asked = state.error instanceof ApiError ? (state.error.body?.retry_after ?? 0) * 1000 : 0;
      return Math.max(asked, Math.min(POLL_ERROR_MAX_MS, POLL_MAX_MS * 2 ** (state.errorUpdateCount - 1)));
    },
  });
}
