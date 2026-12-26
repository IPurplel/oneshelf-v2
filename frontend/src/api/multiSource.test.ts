import { mockApi, problem } from '../test';
import { ApiError } from './client';
import { fetchLatest, fetchSearch } from './multiSource';

const page = (id: string) => ({ source_id: id, items: [] });
const search = (id: string, extra = {}) => ({
  method: 'GET' as const,
  path: `/api/sources/${id}/search`,
  body: page(id),
  ...extra,
});
const ask = (id: string, signal = new AbortController().signal, q = 'x', n = 1) =>
  fetchSearch(id, q, n, ['ar'], signal);
const connections = (api: { calls: { path: string }[] }) => api.calls.filter((c) => c.path === '/api/search');

describe('multiSource', () => {
  it('asks many sources over one connection and answers each as it is ready', async () => {
    let release: () => void = () => {};
    const wait = new Promise<void>((r) => {
      release = r;
    });
    const api = mockApi([search('slow', { wait }), search('fast')]);
    const slow = ask('slow');
    await expect(ask('fast')).resolves.toMatchObject({ source_id: 'fast' });
    release();
    await expect(slow).resolves.toMatchObject({ source_id: 'slow' });
    expect(connections(api)).toHaveLength(1);
  });

  it("one source's failure is its own", async () => {
    mockApi([search('bad', { status: 503, body: problem('SOURCE_UNAVAILABLE', 503) }), search('good')]);
    const bad = ask('bad');
    await expect(ask('good')).resolves.toMatchObject({ source_id: 'good' });
    await expect(bad).rejects.toMatchObject({ status: 503, code: 'SOURCE_UNAVAILABLE' });
  });

  it('a call alone, a later page and a pasted link use the source’s own endpoint', async () => {
    const api = mockApi([search('a'), search('b')]);
    await ask('a');
    await Promise.all([ask('a', undefined, 'x', 2), ask('b', undefined, 'x', 2)]);
    await Promise.all([ask('a', undefined, 'https://a.test/1'), ask('b', undefined, 'https://a.test/1')]);
    expect(connections(api)).toHaveLength(0);
  });

  it('different searches made together are not mixed', async () => {
    const api = mockApi([search('a'), search('b')]);
    await Promise.all(['one', 'two'].flatMap((q) => [ask('a', undefined, q), ask('b', undefined, q)]));
    expect(connections(api)).toHaveLength(2);
  });

  it('a stream that ends early fails only the sources still open', async () => {
    const line = `${JSON.stringify({ source_id: 'a', status: 200, data: page('a') })}\n`;
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(line));
    const lost = ask('b');
    await expect(ask('a')).resolves.toMatchObject({ source_id: 'a' });
    await expect(lost).rejects.toEqual(new ApiError(0, 'NETWORK', '', null));
  });

  it('is dropped only when nobody waits for it any more', async () => {
    let signal: AbortSignal | null | undefined;
    vi.spyOn(globalThis, 'fetch').mockImplementation((_url, init) => {
      signal = init?.signal;
      return new Promise(() => {});
    });
    const [one, two] = [new AbortController(), new AbortController()];
    const settled = Promise.allSettled([ask('a', one.signal), ask('b', two.signal)]);
    await vi.waitFor(() => expect(signal).toBeDefined());
    one.abort();
    expect(signal?.aborted).toBe(false);
    two.abort();
    expect(signal?.aborted).toBe(true);
    for (const s of await settled) expect(s).toMatchObject({ reason: { name: 'AbortError' } });
  });

  it('asked again right after everyone left, it gets a connection of its own', async () => {
    const signals: (AbortSignal | null | undefined)[] = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation((_url, init) => {
      signals.push(init?.signal);
      return new Promise(() => {});
    });
    const gone = new AbortController();
    const left = Promise.allSettled([ask('a', gone.signal), ask('b', gone.signal)]);
    gone.abort(); // a screen that unmounts and mounts again in the same tick
    void ask('a');
    void ask('b');
    for (const s of await left) expect(s).toMatchObject({ reason: { name: 'AbortError' } });
    await vi.waitFor(() => expect(signals.some((s) => s && !s.aborted)).toBe(true));
  });

  it('a latest list goes the same way', async () => {
    const latest = (id: string) => ({ ...search(id), path: `/api/sources/${id}/latest` });
    const api = mockApi([latest('a'), latest('b')]);
    const { signal } = new AbortController();
    await Promise.all([fetchLatest('a', 1, signal), fetchLatest('b', 1, signal)]);
    expect(api.calls.filter((c) => c.path === '/api/latest')).toHaveLength(1);
  });
});
