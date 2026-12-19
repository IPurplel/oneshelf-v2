import { useQuery } from '@tanstack/react-query';
import { api } from './client';
import { keys } from './keys';
import type { SessionState } from './types';

/** E4. Cached until a session change clears the whole cache (plan §5.3). */
export function useSession() {
  return useQuery({
    queryKey: keys.session,
    queryFn: ({ signal }) => api.get<SessionState>('/api/session', { signal }),
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  });
}
