import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { ProfileSettings, ProfileSettingsPatch } from '../../api/types';

export function useReaderSettings() {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: keys.meSettings,
    queryFn: () => api.get<ProfileSettings>('/api/me/settings'),
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: false,
  });
  const mutation = useMutation({
    mutationFn: (patch: ProfileSettingsPatch) => api.patch<ProfileSettings>('/api/me/settings', patch),
    onSuccess: (data) => queryClient.setQueryData(keys.meSettings, data),
  });
  return {
    settings: query.data,
    /** loaded or failed: the reader then falls back to defaults rather than waiting */
    settled: !query.isPending,
    patch: (patch: ProfileSettingsPatch) => mutation.mutate(patch),
  };
}
