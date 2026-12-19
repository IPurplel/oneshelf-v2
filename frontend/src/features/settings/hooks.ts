import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  ContentFilter,
  PinChange,
  Profile,
  ProfileCreate,
  ProfileList,
  ProfileSettings,
  ProfileSettingsPatch,
  ProfileUpdate,
  SessionState,
  SourceInfo,
  SourcePatch,
} from '../../api/types';

export function useProfilesList(enabled = true) {
  return useQuery({
    queryKey: keys.profiles,
    queryFn: ({ signal }) => api.get<ProfileList>('/api/profiles', { signal }),
    enabled,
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
    mutationFn: (body: ProfileSettingsPatch) => api.patch<ProfileSettings>('/api/me/settings', body),
    onSuccess: (settings) => queryClient.setQueryData(keys.meSettings, settings),
  });
}

/** E8-E10: every profile change invalidates `profiles` and `me`. */
function useProfileMutation<V, R>(fn: (v: V) => Promise<R>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.profiles }),
        queryClient.invalidateQueries({ queryKey: keys.me }),
      ]),
  });
}
export const useCreateProfile = () =>
  useProfileMutation((body: ProfileCreate) => api.post<Profile>('/api/profiles', body));
export const useEditProfile = () =>
  useProfileMutation(({ id, body }: { id: string; body: ProfileUpdate }) =>
    api.patch<Profile>(`/api/profiles/${id}`, body),
  );
export const useDeleteProfile = () => useProfileMutation((id: string) => api.del(`/api/profiles/${id}`));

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

/** E19: every source change refreshes `sources` and every search. */
export function usePatchSource(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: SourcePatch) => api.patch<SourceInfo>(`/api/sources/${id}`, body),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.sources }),
        queryClient.invalidateQueries({ queryKey: ['search'] }),
      ]),
  });
}

/** E21 */
export const useRebuildCatalog = () =>
  useMutation({ mutationFn: () => api.post<{ status: string }>('/api/sources/gutenberg/catalog/rebuild') });
