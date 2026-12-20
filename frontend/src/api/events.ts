import type { QueryClient } from '@tanstack/react-query';
import { keys } from './keys';
import type { LiveEvent, LiveEventType } from './types';

const TYPES: LiveEventType[] = ['hello', 'notification', 'notifications_read', 'follow', 'units', 'resync'];

/** Events are thin: the client refetches what it shows (plan §4.3, keys.ts phase-4 comment). */
export function invalidateForEvent(queryClient: QueryClient, event: LiveEvent): void {
  switch (event.type) {
    case 'notification':
      void queryClient.invalidateQueries({ queryKey: keys.notifications.all });
      void queryClient.invalidateQueries({ queryKey: keys.follows.summary });
      break;
    case 'notifications_read':
      // a read also changes E60 `new_units` and E61 `new_unit_ids`
      void queryClient.invalidateQueries({ queryKey: keys.notifications.all });
      void queryClient.invalidateQueries({ queryKey: keys.follows.all });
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

function openStream(onEvent: (event: LiveEvent) => void): () => void {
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

const CHANNEL = 'oneshelf-events';

/**
 * E68. One stream per browser and profile, not per tab (M1: each EventSource holds one of the browser's six
 * HTTP/1.1 connections). A Web Locks leader opens the stream and relays every event on a BroadcastChannel; when
 * the leader goes away the next tab takes the lock, opens the stream and resyncs. Without Web Locks or
 * BroadcastChannel every tab opens its own stream. Reconnects are the browser's own (honouring `retry:`); a
 * permanent error is silent and the normal staleTime refetch covers it. Returns a function that closes it all.
 */
export function connectEvents(onEvent: (event: LiveEvent) => void, profileId = ''): () => void {
  if (typeof EventSource === 'undefined') return () => undefined;
  const locks = typeof navigator === 'undefined' ? undefined : navigator.locks;
  if (!locks || typeof BroadcastChannel === 'undefined') return openStream(onEvent);

  const channel = new BroadcastChannel(CHANNEL);
  const abort = new AbortController();
  let closeStream: (() => void) | undefined;
  let stop: (() => void) | undefined;
  let stopped = false;

  channel.onmessage = (message: MessageEvent<{ profileId?: string; event?: LiveEvent }>) => {
    const { profileId: from, event } = message.data ?? {};
    if (from === profileId && event) onEvent(event);
  };
  const deliver = (event: LiveEvent) => {
    onEvent(event);
    channel.postMessage({ profileId, event });
  };
  const lead = (takeover: boolean) => {
    if (stopped) return Promise.resolve();
    closeStream = openStream(deliver);
    // a tab that took over may have missed events while nobody held the stream
    if (takeover) deliver({ type: 'resync' });
    return new Promise<void>((resolve) => {
      stop = resolve;
    });
  };
  const name = `${CHANNEL}:${profileId}`;
  void locks
    .request(name, { ifAvailable: true }, (lock) => {
      if (lock) return lead(false);
      // someone else leads: wait in the queue and take over when that tab closes
      return locks.request(name, { signal: abort.signal }, () => lead(true)).catch(() => undefined);
    })
    .catch(() => undefined);

  return () => {
    stopped = true;
    abort.abort();
    closeStream?.();
    stop?.();
    channel.close();
  };
}
