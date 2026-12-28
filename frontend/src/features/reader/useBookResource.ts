import { useQuery } from '@tanstack/react-query';
import { isPreparing } from './readerApi';

const POLL_FIRST_MS = 100;
const POLL_MAX_MS = 1000;

/**
 * E30/E32: asks again while the server answers `preparing`, then keeps the answer. A small book is ready within a
 * few hundred ms, so the first questions come quickly; the wait doubles up to one second for a long download.
 */
export function useBookResource<T>(queryKey: readonly unknown[], fetcher: () => Promise<T>) {
  return useQuery({
    queryKey,
    queryFn: fetcher,
    staleTime: (query) => (isPreparing(query.state.data) ? 0 : 5 * 60_000),
    refetchOnWindowFocus: false,
    refetchInterval: (query) =>
      isPreparing(query.state.data)
        ? Math.min(POLL_MAX_MS, POLL_FIRST_MS * 2 ** (query.state.dataUpdateCount - 1))
        : false,
  });
}
