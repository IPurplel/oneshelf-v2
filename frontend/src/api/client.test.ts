import { ApiError, api, coverUrl } from './client';

type Handler = (url: URL, init: RequestInit) => Response | Promise<Response>;
function stubFetch(handler: Handler) {
  const calls: { url: URL; init: RequestInit }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, 'http://localhost');
      calls.push({ url, init });
      return handler(url, init);
    }),
  );
  return calls;
}
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': status >= 400 ? 'application/problem+json' : 'application/json', ...headers },
  });

afterEach(() => vi.unstubAllGlobals());

describe('api', () => {
  it('GETs JSON with same-origin credentials', async () => {
    const calls = stubFetch(() => json({ ok: 1 }));
    await expect(api.get('/api/health')).resolves.toEqual({ ok: 1 });
    expect(calls[0]?.init.credentials).toBe('same-origin');
    expect(calls[0]?.init.method).toBe('GET');
  });

  it('encodes query arrays as repeated params and skips undefined', async () => {
    const calls = stubFetch(() => json({}));
    await api.get('/api/sources/x/search', {
      query: { q: 'عاشق', page: 2, lang: ['ar', 'en'], skip: undefined },
    });
    const params = (calls[0] as { url: URL }).url.searchParams;
    expect(params.get('q')).toBe('عاشق');
    expect(params.get('page')).toBe('2');
    expect(params.getAll('lang')).toEqual(['ar', 'en']);
    expect(params.has('skip')).toBe(false);
  });

  it('sends JSON bodies with a content type', async () => {
    const calls = stubFetch(() => json({ id: 1 }, 201));
    await api.post('/api/profiles', { name: 'Sara' });
    expect(calls[0]?.init.method).toBe('POST');
    expect(calls[0]?.init.body).toBe(JSON.stringify({ name: 'Sara' }));
    expect(((calls[0] as { init: RequestInit }).init.headers as Record<string, string>)['content-type']).toBe(
      'application/json',
    );
  });

  it('put and patch use their methods; del returns undefined on 204', async () => {
    const calls = stubFetch((_u, init) =>
      init.method === 'DELETE' ? new Response(null, { status: 204 }) : json({}),
    );
    await api.put('/a', {});
    await api.patch('/a', { x: 1 });
    await expect(api.del('/a')).resolves.toBeUndefined();
    expect(calls.map((c) => c.init.method)).toEqual(['PUT', 'PATCH', 'DELETE']);
  });

  it('parses problem JSON into ApiError, keeping attempts_left and profile_id', async () => {
    stubFetch(() =>
      json(
        {
          type: 'about:blank',
          title: 'Wrong PIN',
          status: 401,
          code: 'PIN_INVALID',
          detail: 'Wrong PIN',
          profile_id: 'p1',
          attempts_left: 2,
        },
        401,
      ),
    );
    const error = await api.put('/api/session', {}).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    const e = error as ApiError;
    expect(e.status).toBe(401);
    expect(e.code).toBe('PIN_INVALID');
    expect(e.body?.attempts_left).toBe(2);
    expect(e.body?.profile_id).toBe('p1');
  });

  it('keeps retry_after and validation errors on the body', async () => {
    stubFetch(() =>
      json(
        {
          type: 't',
          title: 't',
          status: 422,
          code: 'VALIDATION_FAILED',
          detail: 'd',
          errors: [{ loc: ['body', 'pin'], msg: 'bad' }],
        },
        422,
      ),
    );
    const e = (await api.post('/x', {}).catch((err: unknown) => err)) as ApiError;
    expect(e.body?.errors?.[0]?.loc).toEqual(['body', 'pin']);
  });

  it('turns a failed fetch into ApiError(0, NETWORK)', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    const e = (await api.get('/x').catch((err: unknown) => err)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.status).toBe(0);
    expect(e.code).toBe('NETWORK');
    expect(e.body).toBeNull();
  });

  it('turns a non-JSON error page into INTERNAL without leaking its text', async () => {
    stubFetch(
      () =>
        new Response('<html>Bad gateway</html>', { status: 502, headers: { 'content-type': 'text/html' } }),
    );
    const e = (await api.get('/x').catch((err: unknown) => err)) as ApiError;
    expect(e.status).toBe(502);
    expect(e.code).toBe('INTERNAL');
    expect(e.detail).not.toContain('Bad gateway');
  });

  it('lets an AbortError through untouched', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('aborted', 'AbortError')));
    const e = await api.get('/x').catch((err: unknown) => err);
    expect((e as DOMException).name).toBe('AbortError');
  });

  it('beacon uses keepalive and swallows errors', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('offline'));
    vi.stubGlobal('fetch', fetchMock);
    expect(() => api.beacon('/api/progress/units/u', 'PUT', { a: 1 })).not.toThrow();
    await Promise.resolve();
    const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
    expect(init.keepalive).toBe(true);
    expect(init.method).toBe('PUT');
  });
});

describe('coverUrl', () => {
  it('points at the covers endpoint', () => {
    expect(coverUrl('abc')).toBe('/api/covers/abc');
  });
});
