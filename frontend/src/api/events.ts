import type { QueryClient } from '@tanstack/react-query';
import { keys } from './keys';
import type { LiveEvent, LiveEventType } from './types';

const TYPES: LiveEventType[] = ['hello', 'notification', 'notifications_read', 'follow', 'units', 'resync'];

/** Events are thin: the client refetches what it shows (plan §4.3, keys.ts phase-4 comment). */
export function invalidateForEvent(queryClient: QueryClient, event: LiveEvent): void {
  switch (event.type) {
    case 'notification':
    case 'notifications_read':
      void queryClient.invalidateQueries({ queryKey: keys.notifications.all });
      void queryClient.invalidateQueries({ queryKey: keys.follows.summary });
      break;
    case 'follow':
    case 'units':
      void queryClient.invalidateQueries({ queryKey: keys.follows.all });
      break;
    case 'resync':
      void queryClient.invalidateQueries({ queryKey: keys.follows.all });
      void queryClient.invalidateQueries({ queryKey: keys.notifications.all });
      break;
    default:
      break;
  }
}

/**
 * E68. Opens the event stream and returns a function that closes it. Reconnects are the browser's own
 * (honouring the server's `retry:`); a permanent error is silent and the normal staleTime refetch covers it.
 */
export function connectEvents(onEvent: (event: LiveEvent) => void): () => void {
  if (typeof EventSource === 'undefined') return () => undefined;
  const source = new EventSource('/api/events');
  for (const type of TYPES) {
    source.addEventListener(type, (message) => {
      try {
        const data: unknown = JSON.parse((message as MessageEvent<string>).data);
        if (data && typeof data === 'object') onEvent({ ...(data as LiveEvent), type });
      } catch {
        // a malformed event is dropped; the next one or a resync repairs the view
      }
    });
  }
  source.onerror = () => undefined;
  return () => source.close();
}
