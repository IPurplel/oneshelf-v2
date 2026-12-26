import type { QueryClient } from '@tanstack/react-query';
import { keys } from '../../api/keys';
import { readerContextQuery } from '../reader/readerApi';

/** Warm-up (plan P4): E29 for the one unit the screen's primary action opens, which also warms it server-side,
 * plus the reader route chunk. At most once per unit per cache: the cache itself is the memory, so a profile
 * switch (`queryClient.clear()`) re-warms without anyone having to reset anything (phase-1 LATER 4). */
export function warmUnit(queryClient: QueryClient, unitId: string): void {
  // a watcher that only reads the cache (BookDetails) creates an empty entry: that is not a warm-up
  const state = queryClient.getQueryState(keys.reader(unitId));
  if (state && (state.dataUpdatedAt || state.errorUpdatedAt || state.fetchStatus !== 'idle')) return;
  void queryClient.prefetchQuery(readerContextQuery(unitId));
  void import('../reader/ReaderRoute');
}

/** Kept for existing tests: the cache is the state now, so there is nothing to reset. */
export function resetWarmed(): void {}
