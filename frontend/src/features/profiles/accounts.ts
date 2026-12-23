import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { OwnAccountUpdate, Person, SessionState, SignIn, SignUp } from '../../api/types';
import type { StringKey } from '../../i18n/strings';
import { getClientLabel } from '../../lib/clientId';

/** Mirrors of the server's rules (settings/defaults.py), so a slip is explained before anything is sent. */
export const PASSWORD_MIN = 8;
const USERNAME = /^[\p{L}\p{M}\p{N}._-]{2,30}$/u;

export const usernameProblem = (value: string): StringKey | null =>
  USERNAME.test(value.trim()) ? null : 'accounts.error.username';
export const passwordProblem = (value: string): StringKey | null =>
  value.length >= PASSWORD_MIN ? null : 'accounts.error.password';

/** Sign in on this browser. Another person's cached data is dropped, as on every profile switch. */
export const useSignIn = (onSignedIn: (state: SessionState) => void) =>
  useEnter<SignIn>('sign-in', onSignedIn);

/** Make one's own account and be signed in with it. */
export const useSignUp = (onSignedIn: (state: SessionState) => void) =>
  useEnter<SignUp>('sign-up', onSignedIn);

function useEnter<B extends SignIn>(way: 'sign-in' | 'sign-up', onSignedIn: (state: SessionState) => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ['session', way],
    mutationFn: (body: B) =>
      api.post<SessionState>(`/api/accounts/${way}`, { ...body, client_label: getClientLabel() }),
    gcTime: 0,
    onSuccess: (state) => {
      queryClient.clear();
      queryClient.setQueryData(keys.session, state);
      onSignedIn(state);
    },
  });
}

/** One's own username and password. The owner's first ones turn accounts on for everyone. */
export function useUpdateOwnAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ['session', 'account'],
    mutationFn: (body: OwnAccountUpdate) => api.put<Person>('/api/me/account', body),
    gcTime: 0,
    onSuccess: (person) => {
      queryClient.setQueryData(keys.myAccount, person);
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.session }),
        queryClient.invalidateQueries({ queryKey: keys.profiles }),
      ]);
    },
  });
}

/** The owner opens or closes sign-up. */
export function useSetSignUpOpen() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (open: boolean) => api.put<{ open: boolean }>('/api/accounts/sign-up', { open }),
    onSuccess: ({ open }) =>
      queryClient.setQueryData<SessionState>(keys.session, (state) =>
        state ? { ...state, sign_up_open: open } : state,
      ),
  });
}

export function useVerifyPassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ['session', 'verify'],
    mutationFn: (password: string) => api.post<void>('/api/me/verify-password', { password }),
    gcTime: 0,
    onSuccess: () => queryClient.resetQueries({ queryKey: keys.people }),
  });
}

/** Leave the device for good: the name goes from its picker, the account stays. */
export function useSignOut(profileId: string) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationKey: ['session', 'sign-out'],
    mutationFn: () => api.del(`/api/accounts/device/${profileId}`),
    onSuccess: () => {
      queryClient.clear();
      navigate('/profiles');
    },
  });
}
