import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiError, api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  ContentFilter,
  HiddenSources,
  Person,
  PersonAccountUpdate,
  PersonCreate,
  PersonList,
  PinChange,
  Profile,
  ProfileList,
  ProfileSettings,
  ProfileSettingsPatch,
  ProfileUpdate,
  SessionState,
  SourceInfo,
  SourceList,
  SourcePatch,
} from '../../api/types';
import { accessChangedKey } from '../work/hooks';

/** The picker's list: everyone, or, while accounts are on, who signed in on this browser. */
export function useProfilesList(enabled = true) {
  return useQuery({
    queryKey: keys.profiles,
    queryFn: ({ signal }) => api.get<ProfileList>('/api/profiles', { signal }),
    enabled,
  });
}

/** The people the current profile added (the owner: also themselves). */
export function usePeople(enabled = true) {
  return useQuery({
    queryKey: keys.people,
    queryFn: ({ signal }) => api.get<PersonList>('/api/people', { signal }),
    enabled,
    retry: false,
  });
}

/** E11: also puts the new profile into the session, so the UI language and name follow at once. */
export function useUpdateMe() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ProfileUpdate) => api.patch<Profile>('/api/me', body),
    onSuccess: (profile) => {
      queryClient.setQueryData<SessionState>(keys.session, (state) =>
        state ? { ...state, profile } : state,
      );
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.profiles }),
        queryClient.invalidateQueries({ queryKey: keys.me }),
      ]);
    },
  });
}

/** E12: "set data from response" (plan §5.3). */
export function useUpdateSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    scope: { id: 'me-settings' }, // two quick changes arrive in the order they were made
    mutationFn: (body: ProfileSettingsPatch) => api.patch<ProfileSettings>('/api/me/settings', body),
    onSuccess: (settings) => queryClient.setQueryData(keys.meSettings, settings),
  });
}

/** E8-E10: every profile change invalidates `profiles`, `me` and the session (it may be your own profile). */
function useProfileMutation<V, R>(fn: (v: V) => Promise<R>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: fn,
    gcTime: 0, // a first password may be among the variables
    onError: (error) => {
      // the time the password bought is over: reading the list again brings the password form back
      if (error instanceof ApiError && error.code === 'PASSWORD_REQUIRED')
        void queryClient.invalidateQueries({ queryKey: keys.people });
    },
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.profiles }),
        queryClient.invalidateQueries({ queryKey: keys.me }),
        queryClient.invalidateQueries({ queryKey: keys.session }),
      ]),
  });
}
export const useCreateProfile = () =>
  useProfileMutation((body: PersonCreate) => api.post<Person>('/api/profiles', body));
export const useEditProfile = () =>
  useProfileMutation(({ id, body }: { id: string; body: ProfileUpdate }) =>
    api.patch<Profile>(`/api/profiles/${id}`, body),
  );
export const useDeleteProfile = () => useProfileMutation((id: string) => api.del(`/api/profiles/${id}`));

export const useUpdatePersonAccount = () =>
  useProfileMutation(({ id, body }: { id: string; body: PersonAccountUpdate }) =>
    api.put<Person>(`/api/people/${id}/account`, body),
  );

/** E41 */
export function useContentFilter(profileId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.contentFilter(profileId),
    queryFn: ({ signal }) => api.get<ContentFilter>(`/api/profiles/${profileId}/content-filter`, { signal }),
    enabled,
  });
}

/** E42; the invalidations of plan §5.3 when it is the caller's own filter. */
export function useSaveContentFilter(profileId: string, ownProfileId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ContentFilter) =>
      api.put<ContentFilter>(`/api/profiles/${profileId}/content-filter`, body),
    onSuccess: async (filter) => {
      queryClient.setQueryData(keys.contentFilter(profileId), filter);
      if (profileId !== ownProfileId) return;
      await Promise.all(
        [keys.meSettings, ['search'], keys.shelfAll, keys.continue, ['work']].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}

/** E40: nothing cached changes. */
export const useChangePin = () =>
  useMutation({
    mutationFn: (body: PinChange) => api.put<void>('/api/me/pin', body),
    gcTime: 0,
  });

/** E18 for the owner with the sources hidden from their own profile included, so a hidden source can be shown
 * again. The key extends `keys.sources`, so every `sources` invalidation reaches it. */
export function useAllSources() {
  return useQuery({
    queryKey: [...keys.sources, 'with-hidden'],
    queryFn: ({ signal }) =>
      api.get<SourceList>('/api/sources', { query: { include_hidden: 'true' }, signal }),
  });
}

/** E19: every source change refreshes `sources` (with its `latest` keys) and every search. A changed access level
 * also marks the source's work pages: their unit lists are stale until the next E26 finishes refreshing. */
export function usePatchSource(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: SourcePatch) => api.patch<SourceInfo>(`/api/sources/${id}`, body),
    onSuccess: (_info, body) => {
      const accessChanged = body.settings !== undefined && 'access' in body.settings;
      if (accessChanged) queryClient.setQueryData(accessChangedKey(id), Date.now());
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.sources }),
        queryClient.invalidateQueries({ queryKey: ['search'] }),
        ...(accessChanged
          ? [
              queryClient.invalidateQueries({ queryKey: ['track'] }),
              queryClient.invalidateQueries({ queryKey: ['work'] }),
            ]
          : []),
      ]);
    },
  });
}

/** E45 GET (owner) */
export function useHiddenSources(profileId: string, enabled: boolean) {
  return useQuery({
    queryKey: keys.hiddenSources(profileId),
    queryFn: ({ signal }) => api.get<HiddenSources>(`/api/profiles/${profileId}/hidden-sources`, { signal }),
    enabled,
  });
}

/** E45 PUT; for the owner's own profile everything a source filter touches is re-read (like E42). */
export function useSaveHiddenSources(profileId: string, ownProfileId: string | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: HiddenSources) =>
      api.put<HiddenSources>(`/api/profiles/${profileId}/hidden-sources`, body),
    onSuccess: async (hidden) => {
      queryClient.setQueryData(keys.hiddenSources(profileId), hidden);
      if (profileId !== ownProfileId) return;
      await Promise.all(
        [keys.sources, ['search'], keys.shelfAll, keys.continue, ['work']].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}

/** E21 */
export const useRebuildCatalog = (sourceId: string) =>
  useMutation({
    mutationFn: () => api.post<{ status: string }>(`/api/sources/${sourceId}/catalog/rebuild`),
  });
