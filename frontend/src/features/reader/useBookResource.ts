import { useQuery } from '@tanstack/react-query';
import { isPreparing } from './readerApi';

/** E30/E32: re-polls every second while the server answers `preparing`, then keeps the answer. */
export function useBookResource<T>(queryKey: readonly unknown[], fetcher: () => Promise<T>) {
  return useQuery({
    queryKey,
    queryFn: fetcher,
    staleTime: (query) => (isPreparing(query.state.data) ? 0 : 5 * 60_000),
    refetchOnWindowFocus: false,
    refetchInterval: (query) => (isPreparing(query.state.data) ? 1000 : false),
  });
}
