import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { SessionSelect, SessionState } from '../../api/types';
import { getClientLabel } from '../../lib/clientId';

/** E5. `mutationKey: ['session', 'select']` so RequireProfile leaves PIN errors to the dialog (review A2).
 * A profile switch clears the whole cache: one profile's data is never shown to another (plan §5.3). */
export function useSelectProfile(onSelected?: (state: SessionState) => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ['session', 'select'],
    mutationFn: ({ profileId, pin }: { profileId: string; pin?: string }) => {
      const body: SessionSelect = { profile_id: profileId, client_label: getClientLabel() };
      if (pin) body.pin = pin;
      return api.put<SessionState>('/api/session', body);
    },
    // The PIN must not outlive the call inside the mutation cache.
    gcTime: 0,
    onSuccess: (state) => {
      queryClient.clear();
      queryClient.setQueryData(keys.session, state);
      onSelected?.(state);
    },
  });
}

/** Only same-site paths are followed after a profile is chosen. */
export function safeNext(next: string | null): string {
  return next?.startsWith('/') && !next.startsWith('//') ? next : '/';
}
