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

// every connection a test opens is closed after it, so no listener outlives its test
const cleanups: (() => void)[] = [];
const track = (close: () => void) => {
  cleanups.push(close);
  return close;
};
afterEach(() => {
  for (const close of cleanups.splice(0)) close();
});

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
  it('notifications_read also invalidates follows', () => {
    const { qc, keysOf } = spied();
    invalidateForEvent(qc, { type: 'notifications_read' });
    expect(keysOf()).toEqual([keys.notifications.all, keys.follows.all]);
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
    track(connectEvents((e) => seen.push(e)));
    const es = FakeEventSource.instances[0];
    expect(es?.url).toBe('/api/events');
    es?.emit('notification', { type: 'notification', unread: 3 });
    es?.emit('resync');
    expect(seen).toEqual([{ type: 'notification', unread: 3 }, { type: 'resync' }]);
  });
  it('ignores a malformed payload', () => {
    const seen: LiveEvent[] = [];
    track(connectEvents((e) => seen.push(e)));
    FakeEventSource.instances[0]?.listeners.get('follow')?.(new MessageEvent('follow', { data: 'nope' }));
    expect(seen).toEqual([]);
  });
  it('closes when the returned function is called (profile switch / logout)', () => {
    const close = connectEvents(() => undefined);
    close();
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
  });
  it('stays silent on errors and leaves reconnecting to the browser', () => {
    track(connectEvents(() => undefined));
    const es = FakeEventSource.instances[0];
    expect(() => es?.onerror?.()).not.toThrow();
    expect(es?.closed).toBe(false);
  });
  it('does nothing where EventSource is missing', () => {
    vi.stubGlobal('EventSource', undefined);
    expect(() => connectEvents(() => undefined)()).not.toThrow();
  });
});

/** Fakes of Web Locks and BroadcastChannel shared by every "tab" of one test (one browser). */
class FakeLocks {
  held = new Map<string, { release: () => void }>();
  queue = new Map<string, Array<() => void>>();
  request(name: string, a: unknown, b?: unknown): Promise<unknown> {
    const opts = (typeof a === 'function' ? {} : a) as { ifAvailable?: boolean; signal?: AbortSignal };
    const cb = (typeof a === 'function' ? a : b) as (lock: object | null) => Promise<unknown>;
    return new Promise((resolve, reject) => {
      const run = () => {
        const release = () => {
          this.held.delete(name);
          this.queue.get(name)?.shift()?.();
        };
        this.held.set(name, { release });
        void Promise.resolve(cb({ name })).then(resolve, reject).finally(release);
      };
      if (!this.held.has(name)) {
        run();
        return;
      }
      if (opts.ifAvailable) {
        void Promise.resolve(cb(null)).then(resolve, reject);
        return;
      }
      const waiter = run;
      this.queue.set(name, [...(this.queue.get(name) ?? []), waiter]);
      opts.signal?.addEventListener('abort', () => {
        this.queue.set(
          name,
          (this.queue.get(name) ?? []).filter((w) => w !== waiter),
        );
        reject(new DOMException('aborted', 'AbortError'));
      });
    });
  }
  /** A tab holding `name` goes away: its lock is released. */
  releaseAll(name: string) {
    this.held.get(name)?.release();
  }
}

class FakeChannel {
  static all: FakeChannel[] = [];
  onmessage: ((e: MessageEvent) => void) | null = null;
  closed = false;
  constructor(public name: string) {
    FakeChannel.all.push(this);
  }
  postMessage(data: unknown) {
    for (const c of FakeChannel.all) {
      if (c !== this && !c.closed && c.name === this.name)
        c.onmessage?.(new MessageEvent('message', { data }));
    }
  }
  close() {
    this.closed = true;
  }
}

describe('connectEvents across tabs (M1)', () => {
  let locks: FakeLocks;
  beforeEach(() => {
    locks = new FakeLocks();
    FakeChannel.all = [];
    vi.stubGlobal('navigator', { locks });
    vi.stubGlobal('BroadcastChannel', FakeChannel);
  });
  const flush = () => new Promise((r) => setTimeout(r, 0));

  it('two tabs of one profile open one EventSource and both invalidate on an event', async () => {
    const a: LiveEvent[] = [];
    const b: LiveEvent[] = [];
    track(connectEvents((e) => a.push(e), 'p1'));
    await flush();
    track(connectEvents((e) => b.push(e), 'p1'));
    await flush();
    expect(FakeEventSource.instances).toHaveLength(1);
    FakeEventSource.instances[0]?.emit('units', { type: 'units' });
    expect(a).toEqual([{ type: 'units' }]);
    expect(b).toEqual([{ type: 'units' }]);
  });

  it('when the leader closes, the follower opens the stream and resyncs', async () => {
    const b: LiveEvent[] = [];
    const closeA = connectEvents(() => undefined, 'p1');
    await flush();
    track(connectEvents((e) => b.push(e), 'p1'));
    await flush();
    closeA();
    await flush();
    expect(FakeEventSource.instances).toHaveLength(2);
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
    expect(b).toEqual([{ type: 'resync' }]);
    FakeEventSource.instances[1]?.emit('follow', { type: 'follow' });
    expect(b).toEqual([{ type: 'resync' }, { type: 'follow' }]);
  });

  it('two profiles hold two leaders', async () => {
    const a: LiveEvent[] = [];
    const b: LiveEvent[] = [];
    track(connectEvents((e) => a.push(e), 'p1'));
    track(connectEvents((e) => b.push(e), 'p2'));
    await flush();
    expect(FakeEventSource.instances).toHaveLength(2);
    FakeEventSource.instances[0]?.emit('units', { type: 'units' });
    expect(a).toEqual([{ type: 'units' }]);
    expect(b).toEqual([]);
  });

  it('falls back to one stream per tab where locks or BroadcastChannel are missing', () => {
    vi.stubGlobal('navigator', {});
    track(connectEvents(() => undefined, 'p1'));
    track(connectEvents(() => undefined, 'p1'));
    expect(FakeEventSource.instances).toHaveLength(2);
  });
});

describe('connectEvents on plain http (no Web Locks): only visible tabs hold a stream', () => {
  // live 2026-12-22 on http://<LAN ip>: navigator.locks is undefined, every tab kept its own stream, and
  // tabs 7 and 8 stayed blank (HTTP/1.1 allows six connections per host)
  let visibility: DocumentVisibilityState;
  const setVisibility = (v: DocumentVisibilityState) => {
    visibility = v;
    document.dispatchEvent(new Event('visibilitychange'));
  };
  beforeEach(() => {
    visibility = 'visible';
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);
    vi.stubGlobal('navigator', {});
  });
  const opened: (() => void)[] = [];
  const connect = (onEvent: (e: LiveEvent) => void = () => undefined) => {
    const close = connectEvents(onEvent, 'p1');
    opened.push(close);
    return close;
  };
  afterEach(() => {
    for (const close of opened.splice(0)) close();
    vi.restoreAllMocks();
  });

  it('closes the stream when the tab is hidden and reopens it with a resync when shown', () => {
    const seen: LiveEvent[] = [];
    connect((e) => seen.push(e));
    expect(FakeEventSource.instances).toHaveLength(1);
    setVisibility('hidden');
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
    setVisibility('visible');
    expect(FakeEventSource.instances).toHaveLength(2);
    expect(FakeEventSource.instances[1]?.closed).toBe(false);
    expect(seen).toEqual([{ type: 'resync' }]); // events missed while hidden are refetched
  });

  it('a tab opened in the background holds no stream until it is shown', () => {
    visibility = 'hidden';
    connect();
    expect(FakeEventSource.instances).toHaveLength(0);
    setVisibility('visible');
    expect(FakeEventSource.instances).toHaveLength(1);
  });

  it('closes on pagehide, so pages left behind do not hold connections', () => {
    connect();
    window.dispatchEvent(new Event('pagehide'));
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
  });

  it('the returned function closes it and stops listening', () => {
    connect()();
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
    setVisibility('hidden');
    setVisibility('visible');
    expect(FakeEventSource.instances).toHaveLength(1);
  });
});
