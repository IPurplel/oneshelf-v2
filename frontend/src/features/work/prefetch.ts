import type { QueryClient } from '@tanstack/react-query';
import { readerContextQuery } from '../reader/readerApi';

const warmed = new Set<string>();

/** Warm-up (plan P4): E29 for the one unit the screen's primary action opens, which also warms it server-side,
 * plus the reader route chunk. At most once per unit per page load; never a whole chapter list. */
export function warmUnit(queryClient: QueryClient, unitId: string): void {
  if (warmed.has(unitId)) return;
  warmed.add(unitId);
  void queryClient.prefetchQuery(readerContextQuery(unitId));
  void import('../reader/ReaderRoute');
}

/** Tests start from a clean slate. */
export function resetWarmed(): void {
  warmed.clear();
}
