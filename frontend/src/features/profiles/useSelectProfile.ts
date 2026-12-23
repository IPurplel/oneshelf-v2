import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ApiError, api } from '../../api/client';
import { keys } from '../../api/keys';
import type { SessionSelect, SessionState } from '../../api/types';
import { getClientLabel } from '../../lib/clientId';

/** The chosen profile does not exist for this browser. */
export const isGone = (error: unknown): boolean => error instanceof ApiError && error.code === 'NOT_FOUND';

/** E5. `mutationKey: ['session', 'select']` so RequireProfile leaves PIN errors to the dialog (review A2).
 * A profile switch clears the whole cache: one profile's data is never shown to another (plan §5.3). */
export function useSelectProfile(onSelected?: (state: SessionState) => void) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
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
    // The name is not on this device any more: signed out in another tab, or accounts were turned on meanwhile.
    // The picker asks again and shows what is true now.
    onError: (error) => {
      if (!isGone(error)) return;
      void queryClient.invalidateQueries({ queryKey: keys.session });
      void queryClient.invalidateQueries({ queryKey: keys.profiles });
    },
  });
  const { mutate, reset } = mutation;
  // A PIN attempt is settled when it answers: reset, so the variables (the PIN) leave the mutation cache even
  // while this component stays mounted. The caller keeps what it needs from the error in its own callbacks.
  const mutateWithPin: typeof mutate = (variables, options) =>
    mutate(variables, {
      ...options,
      onSettled: (data, error, vars, onMutateResult, context) => {
        options?.onSettled?.(data, error, vars, onMutateResult, context);
        if (vars.pin) reset();
      },
    });
  return { ...mutation, mutate: mutateWithPin };
}

/** Only same-site paths are followed after a profile is chosen. */
export function safeNext(next: string | null): string {
  return next?.startsWith('/') && !next.startsWith('//') ? next : '/';
}
