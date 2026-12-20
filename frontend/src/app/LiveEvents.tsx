import { useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { connectEvents, invalidateForEvent } from '../api/events';
import { useSession } from '../api/session';

/** Mounted once in the Shell: one event stream per signed-in profile, closed on switch or logout. */
export default function LiveEvents() {
  const queryClient = useQueryClient();
  const profileId = useSession().data?.profile?.id;
  useEffect(() => {
    if (!profileId) return;
    return connectEvents((event) => invalidateForEvent(queryClient, event));
  }, [profileId, queryClient]);
  return null;
}
