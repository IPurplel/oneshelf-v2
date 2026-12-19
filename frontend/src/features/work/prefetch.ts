import type { QueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { ReaderContext } from '../../api/types';

const warmed = new Set<string>();

/** Warm-up (plan P4): E29 for the one unit the screen's primary action opens, which also warms it server-side,
 * plus the reader route chunk. At most once per unit per page load; never a whole chapter list. */
export function warmUnit(queryClient: QueryClient, unitId: string): void {
  if (warmed.has(unitId)) return;
  warmed.add(unitId);
  void queryClient.prefetchQuery({
    queryKey: keys.reader(unitId),
    queryFn: ({ signal }) => api.get<ReaderContext>(`/api/reader/units/${unitId}`, { signal }),
    staleTime: 60_000,
  });
  void import('../reader/ReaderRoute');
}

/** Tests start from a clean slate. */
export function resetWarmed(): void {
  warmed.clear();
}
