import { QueryClient } from '@tanstack/react-query';
import { connectEvents, invalidateForEvent } from './events';
import { keys } from './keys';
import type { LiveEvent, LiveEventType } from './types';

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  url: string;
  closed = false;
  onerror: (() => void) | null = null;
  listeners = new Map<string, (e: MessageEvent) => void>();
  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }
  addEventListener(type: string, fn: (e: MessageEvent) => void) {
    this.listeners.set(type, fn);
  }
  close() {
    this.closed = true;
  }
  emit(type: LiveEventType, data: unknown = { type }) {
    this.listeners.get(type)?.(new MessageEvent(type, { data: JSON.stringify(data) }));
  }
}

beforeEach(() => {
  FakeEventSource.instances = [];
  vi.stubGlobal('EventSource', FakeEventSource);
});
afterEach(() => vi.unstubAllGlobals());

function spied() {
  const qc = new QueryClient();
  const spy = vi.spyOn(qc, 'invalidateQueries');
  const keysOf = () => spy.mock.calls.map((c) => (c[0] as { queryKey: unknown }).queryKey);
  return { qc, keysOf };
}

describe('invalidateForEvent', () => {
  it('notification invalidates notifications and the summary', () => {
    const { qc, keysOf } = spied();
    invalidateForEvent(qc, { type: 'notification' });
    expect(keysOf()).toEqual([keys.notifications.all, keys.follows.summary]);
  });
  it('notifications_read invalidates notifications and the summary', () => {
    const { qc, keysOf } = spied();
    invalidateForEvent(qc, { type: 'notifications_read' });
    expect(keysOf()).toEqual([keys.notifications.all, keys.follows.summary]);
  });
  it.each(['follow', 'units'] as const)('%s invalidates follows.all', (type) => {
    const { qc, keysOf } = spied();
    invalidateForEvent(qc, { type });
    expect(keysOf()).toEqual([keys.follows.all]);
  });
  it('resync invalidates both families', () => {
    const { qc, keysOf } = spied();
    invalidateForEvent(qc, { type: 'resync' });
    expect(keysOf()).toEqual([keys.follows.all, keys.notifications.all]);
  });
  it('hello changes nothing', () => {
    const { qc, keysOf } = spied();
    invalidateForEvent(qc, { type: 'hello' });
    expect(keysOf()).toEqual([]);
  });
});

describe('connectEvents', () => {
  it('opens /api/events and forwards each parsed event', () => {
    const seen: LiveEvent[] = [];
    connectEvents((e) => seen.push(e));
    const es = FakeEventSource.instances[0];
    expect(es?.url).toBe('/api/events');
    es?.emit('notification', { type: 'notification', unread: 3 });
    es?.emit('resync');
    expect(seen).toEqual([{ type: 'notification', unread: 3 }, { type: 'resync' }]);
  });
  it('ignores a malformed payload', () => {
    const seen: LiveEvent[] = [];
    connectEvents((e) => seen.push(e));
    FakeEventSource.instances[0]?.listeners.get('follow')?.(new MessageEvent('follow', { data: 'nope' }));
    expect(seen).toEqual([]);
  });
  it('closes when the returned function is called (profile switch / logout)', () => {
    const close = connectEvents(() => undefined);
    close();
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
  });
  it('stays silent on errors and leaves reconnecting to the browser', () => {
    connectEvents(() => undefined);
    const es = FakeEventSource.instances[0];
    expect(() => es?.onerror?.()).not.toThrow();
    expect(es?.closed).toBe(false);
  });
  it('does nothing where EventSource is missing', () => {
    vi.stubGlobal('EventSource', undefined);
    expect(() => connectEvents(() => undefined)()).not.toThrow();
  });
});
