import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/client';
import type { Locator, Progress, ProgressWrite } from '../../api/types';
import { ProgressSyncCore, sameLocator } from './progressSync';

const loc = (page: number): Locator => ({ type: 'pages', page_index: page, page_count: 18 });
const progress = (revision: number, page: number | null, extra: Partial<Progress> = {}): Progress => ({
  unit_id: 'u1',
  work_id: 'w1',
  state: 'partial',
  locator: page === null ? null : loc(page),
  fraction: 0.2,
  revision,
  client_id: 'other',
  client_label: 'Phone',
  updated_at: '2026-12-19T10:00:00Z',
  ...extra,
});

function setup(initial: Progress = progress(0, null)) {
  const writes: ProgressWrite[] = [];
  const beacons: ProgressWrite[] = [];
  const saved: Progress[] = [];
  const conflicts: (Progress | null)[] = [];
  let server = initial;
  let putImpl: (body: ProgressWrite) => Promise<Progress> = async (body) => {
    server = progress(server.revision + 1, body.locator.type === 'pages' ? body.locator.page_index : 0, {
      client_id: body.client_id,
    });
    return server;
  };
  const core = new ProgressSyncCore({
    debounceMs: 1500,
    clientId: 'me',
    clientLabel: 'Desktop',
    get: async () => server,
    put: (body) => {
      writes.push(body);
      return putImpl(body);
    },
    beacon: (body) => beacons.push(body),
    onSaved: (p) => saved.push(p),
    onConflict: (c) => conflicts.push(c),
  });
  return {
    core,
    writes,
    beacons,
    saved,
    conflicts,
    setServer: (p: Progress) => {
      server = p;
    },
    setPut: (fn: typeof putImpl) => {
      putImpl = fn;
    },
  };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe('ProgressSyncCore', () => {
  it('debounces saves by 1.5 s and sends only the latest locator', async () => {
    const { core, writes } = setup();
    await core.load();
    core.save(loc(1), 0.1);
    vi.advanceTimersByTime(1000);
    core.save(loc(2), 0.2);
    vi.advanceTimersByTime(1499);
    expect(writes).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(1);
    expect(writes).toHaveLength(1);
    expect(writes[0]).toMatchObject({
      base_revision: 0,
      locator: loc(2),
      client_id: 'me',
      client_label: 'Desktop',
    });
  });

  it('keeps the revision returned by a save for the next write', async () => {
    const { core, writes, saved } = setup();
    await core.load();
    core.save(loc(1), 0.1);
    await vi.advanceTimersByTimeAsync(1500);
    expect(saved).toHaveLength(1);
    core.save(loc(2), 0.2);
    await vi.advanceTimersByTimeAsync(1500);
    expect(writes[1]?.base_revision).toBe(1);
  });

  it('flush sends at once and cancels the timer', async () => {
    const { core, writes } = setup();
    await core.load();
    core.save(loc(3), 0.3, 'read');
    await core.flush();
    expect(writes).toHaveLength(1);
    expect(writes[0]?.state).toBe('read');
    await vi.advanceTimersByTimeAsync(3000);
    expect(writes).toHaveLength(1);
  });

  it('beacon on hidden carries the pending write and cancels the timer', async () => {
    const { core, writes, beacons } = setup();
    await core.load();
    core.save(loc(4), 0.4);
    core.flushBeacon();
    expect(beacons).toHaveLength(1);
    expect(beacons[0]?.locator).toEqual(loc(4));
    await vi.advanceTimersByTimeAsync(3000);
    expect(writes).toHaveLength(0);
  });

  it('a 409 exposes a conflict and stops saving', async () => {
    const { core, writes, conflicts, setPut } = setup();
    await core.load();
    const server = progress(5, 9);
    setPut(async () => {
      throw new ApiError(409, 'PROGRESS_CONFLICT', '', {
        type: '',
        title: '',
        status: 409,
        code: 'PROGRESS_CONFLICT',
        detail: '',
        current: server,
      });
    });
    core.save(loc(2), 0.1);
    await vi.advanceTimersByTimeAsync(1500);
    expect(conflicts.at(-1)).toEqual(server);
    core.save(loc(3), 0.2);
    await vi.advanceTimersByTimeAsync(3000);
    expect(writes).toHaveLength(1);
  });

  it('Go there adopts the server revision and clears the conflict', async () => {
    const { core, writes, conflicts, setPut } = setup();
    await core.load();
    const server = progress(5, 9);
    setPut(async () => {
      throw new ApiError(409, 'PROGRESS_CONFLICT', '', {
        type: '',
        title: '',
        status: 409,
        code: 'PROGRESS_CONFLICT',
        detail: '',
        current: server,
      });
    });
    core.save(loc(2), 0.1);
    await vi.advanceTimersByTimeAsync(1500);
    core.goThere();
    expect(conflicts.at(-1)).toBeNull();
    setPut(async (b) => progress(b.base_revision + 1, 9));
    core.save(loc(10), 0.5);
    await vi.advanceTimersByTimeAsync(1500);
    expect(writes.at(-1)?.base_revision).toBe(5);
  });

  it('Stay here re-sends the local position with the server revision', async () => {
    const { core, writes, setPut } = setup();
    await core.load();
    const server = progress(5, 9);
    setPut(async () => {
      throw new ApiError(409, 'PROGRESS_CONFLICT', '', {
        type: '',
        title: '',
        status: 409,
        code: 'PROGRESS_CONFLICT',
        detail: '',
        current: server,
      });
    });
    core.save(loc(2), 0.1);
    await vi.advanceTimersByTimeAsync(1500);
    setPut(async (b) => progress(b.base_revision + 1, 2));
    await core.stayHere();
    expect(writes.at(-1)).toMatchObject({ base_revision: 5, locator: loc(2) });
  });

  it('Stay here with no unsaved change re-sends the position the reader opened at', async () => {
    const { core, writes, conflicts, setServer, setPut } = setup(progress(2, 6, { fraction: 0.35 }));
    await core.load();
    setServer(progress(7, 12));
    await core.refetch();
    expect(conflicts.at(-1)?.revision).toBe(7);
    setPut(async (b) => progress(b.base_revision + 1, 6));
    await core.stayHere();
    expect(writes.at(-1)).toMatchObject({ base_revision: 7, locator: loc(6), fraction: 0.35 });
  });

  it('a place saved before the first answer arrived is not replaced by the old one', async () => {
    const { core, writes, conflicts, setServer } = setup(progress(3, 2));
    const loading = core.load();
    core.save(loc(9), 0.5);
    await loading;
    await core.flush();
    expect(writes[0]).toMatchObject({ base_revision: 3, locator: loc(9) });
    setServer(progress(8, 9)); // another device reached the same page
    await core.refetch();
    expect(conflicts).toEqual([]);
    core.dispose();
  });

  it('a refetch with a newer revision and a different locator is a conflict', async () => {
    const { core, conflicts, setServer } = setup();
    await core.load();
    core.save(loc(2), 0.1);
    await core.flush();
    setServer(progress(7, 12));
    await core.refetch();
    expect(conflicts.at(-1)?.revision).toBe(7);
  });

  it('a refetch with a newer revision and the same locator adopts it silently', async () => {
    const { core, conflicts, writes, setServer } = setup();
    await core.load();
    core.save(loc(12), 0.1);
    await core.flush();
    setServer(progress(7, 12));
    await core.refetch();
    expect(conflicts).toEqual([]);
    core.save(loc(13), 0.2);
    await core.flush();
    expect(writes.at(-1)?.base_revision).toBe(7);
  });

  it('refetch before the user has a position is not a conflict', async () => {
    const { core, conflicts, setServer } = setup();
    await core.load();
    setServer(progress(3, 8));
    await core.refetch();
    expect(conflicts).toEqual([]);
  });

  it('load returns the stored progress', async () => {
    const { core } = setup(progress(2, 6));
    const p = await core.load();
    expect(p.revision).toBe(2);
  });
});

describe('sameLocator', () => {
  it('compares pages by index and epub by spine and rounded progression', () => {
    expect(sameLocator(loc(3), loc(3))).toBe(true);
    expect(sameLocator(loc(3), loc(4))).toBe(false);
    const a: Locator = { type: 'epub', spine_index: 1, progression: 0.401, spine_count: 9 };
    const b: Locator = { type: 'epub', spine_index: 1, progression: 0.404, spine_count: 9 };
    expect(sameLocator(a, b)).toBe(true);
    expect(sameLocator(a, { ...b, spine_index: 2 })).toBe(false);
    expect(sameLocator(null, loc(1))).toBe(false);
  });
});

const conflictError = (current: Progress) =>
  new ApiError(409, 'PROGRESS_CONFLICT', '', {
    type: '',
    title: '',
    status: 409,
    code: 'PROGRESS_CONFLICT',
    detail: '',
    current,
  });
/** a put that stays in flight until the test settles it */
function deferred() {
  const calls: { body: ProgressWrite; ok: (p: Progress) => void; fail: (e: unknown) => void }[] = [];
  const put = (body: ProgressWrite) =>
    new Promise<Progress>((ok, fail) => {
      calls.push({ body, ok, fail });
    });
  return { calls, put };
}

describe('ProgressSyncCore: own writes and failures', () => {
  it('adopt takes over the revision of an own mark-read, so the next save is not stale', async () => {
    const { core, writes, conflicts } = setup(progress(2, 6));
    await core.load();
    core.adopt(progress(3, 6, { state: 'read', fraction: 1, client_id: null }));
    core.save(loc(7), 0.4);
    await core.flush();
    expect(writes[0]?.base_revision).toBe(3);
    expect(conflicts).toEqual([]);
  });

  it('a save in flight during a mark-read is resent, not shown as a conflict', async () => {
    const { core, conflicts, setPut } = setup(progress(2, 6));
    const d = deferred();
    setPut(d.put);
    await core.load();
    core.save(loc(7), 0.4);
    await vi.advanceTimersByTimeAsync(1500);
    const marked = progress(3, 6, { state: 'read', client_id: null });
    core.adopt(marked);
    d.calls[0]?.fail(conflictError(marked));
    await vi.advanceTimersByTimeAsync(0);
    expect(d.calls[1]?.body).toMatchObject({ base_revision: 3, locator: loc(7) });
    expect(conflicts.filter(Boolean)).toEqual([]);
  });

  it('keeps one PUT in flight, then sends only the latest position', async () => {
    const { core, setPut } = setup();
    const d = deferred();
    setPut(d.put);
    await core.load();
    core.save(loc(1), 0.1);
    await vi.advanceTimersByTimeAsync(1500);
    core.save(loc(2), 0.2);
    await vi.advanceTimersByTimeAsync(1500);
    core.save(loc(3), 0.3);
    await vi.advanceTimersByTimeAsync(1500);
    expect(d.calls).toHaveLength(1);
    d.calls[0]?.ok(progress(1, 1, { client_id: 'me' }));
    await vi.advanceTimersByTimeAsync(0);
    expect(d.calls).toHaveLength(2);
    expect(d.calls[1]?.body).toMatchObject({ base_revision: 1, locator: loc(3) });
  });

  it('a beacon while a PUT is in flight builds on the revision that PUT will produce', async () => {
    const { core, beacons, setPut } = setup(progress(2, 6));
    setPut(deferred().put);
    await core.load();
    core.save(loc(7), 0.4);
    await vi.advanceTimersByTimeAsync(1500);
    core.save(loc(8), 0.5);
    core.flushBeacon();
    expect(beacons[0]).toMatchObject({ base_revision: 3, locator: loc(8) });
  });

  it('a failed write is kept and retried on the next flush, without looping', async () => {
    const { core, writes, setPut } = setup();
    setPut(async () => {
      throw new TypeError('offline');
    });
    await core.load();
    core.save(loc(5), 0.5);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(writes).toHaveLength(1);
    await core.flush();
    expect(writes).toHaveLength(2);
    expect(writes[1]?.locator).toEqual(loc(5));
  });

  it('a failed write does not replace a newer one', async () => {
    const { core, setPut } = setup();
    const d = deferred();
    setPut(d.put);
    await core.load();
    core.save(loc(1), 0.1);
    await vi.advanceTimersByTimeAsync(1500);
    core.save(loc(2), 0.2);
    d.calls[0]?.fail(new TypeError('offline'));
    await vi.advanceTimersByTimeAsync(1500);
    expect(d.calls[1]?.body.locator).toEqual(loc(2));
  });

  it('a conflict with our own earlier write (lost response or beacon) is resent silently', async () => {
    const { core, writes, conflicts, setPut } = setup(progress(2, 6));
    let first = true;
    setPut(async (body) => {
      if (first) {
        first = false;
        throw conflictError(progress(3, 6, { client_id: 'me' }));
      }
      return progress(body.base_revision + 1, 7, { client_id: 'me' });
    });
    await core.load();
    core.save(loc(7), 0.4);
    await core.flush();
    expect(writes[1]?.base_revision).toBe(3);
    expect(conflicts).toEqual([]);
  });
});
