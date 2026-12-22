import { useQuery } from '@tanstack/react-query';
import { api } from './client';
import { keys } from './keys';
import type { SessionState } from './types';

declare global {
  interface Window {
    /** started by the script in <head> while the bundle was still downloading (scripts/fast-load.ts) */
    __session?: Promise<Response> | undefined;
  }
}

/** The early answer, once; anything but a plain success is asked again the normal way. */
async function early(): Promise<SessionState | null> {
  const started = window.__session;
  window.__session = undefined;
  try {
    const response = await started;
    return response?.ok ? ((await response.json()) as SessionState) : null;
  } catch {
    return null;
  }
}

/** E4. Cached until a session change clears the whole cache (plan §5.3). */
export function useSession() {
  return useQuery({
    queryKey: keys.session,
    queryFn: async ({ signal }) =>
      (window.__session ? await early() : null) ?? api.get<SessionState>('/api/session', { signal }),
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  });
}
