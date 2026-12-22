import { vi } from 'vitest';

export interface MockRoute {
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  /** string: exact match on the pathname (query ignored, read it in `handler`); RegExp: tested on pathname + search */
  path: string | RegExp;
  status?: number;
  body?: unknown;
  /** the answer waits for this (a slow source); the other sources of a many-source call do not */
  wait?: Promise<void>;
  handler?: (req: { body: unknown; url: URL }) => { status?: number; body?: unknown };
}
export interface Call {
  method: string;
  path: string;
  url: URL;
  body: unknown;
}

const unmatched: string[] = [];

/**
 * Ambient routes: requests the shell and screens make on the side in every test. Empty answers; an explicit
 * route in a test is matched first and wins. Phase 4 (P4-0): follows; phase 5: organise slot on the work page,
 * annotations under a reader page.
 */
const ambientRoutes: MockRoute[] = [
  { method: 'GET', path: '/api/follows/summary', body: { unread: 0, works: [] } },
  {
    method: 'GET',
    path: /^\/api\/works\/[^/]+\/follows$/,
    handler: ({ url }) => ({ body: { work_id: url.pathname.split('/')[3], tracks: [] } }),
  },
  // phase 5
  { method: 'GET', path: '/api/collections', body: { items: [] } },
  { method: 'GET', path: '/api/tags', body: { items: [] } },
  {
    method: 'GET',
    path: /^\/api\/works\/[^/]+\/tags$/,
    handler: ({ url }) => ({ body: { work_id: url.pathname.split('/')[3], tags: [] } }),
  },
  {
    method: 'GET',
    path: /^\/api\/works\/[^/]+\/note$/,
    handler: ({ url }) => ({
      body: { work_id: url.pathname.split('/')[3], text: '', revision: 0, updated_at: null },
    }),
  },
  {
    method: 'GET',
    path: /^\/api\/works\/[^/]+\/annotations$/,
    handler: ({ url }) => ({ body: { work_id: url.pathname.split('/')[3], groups: [] } }),
  },
  {
    method: 'GET',
    path: /^\/api\/units\/[^/]+\/annotations$/,
    handler: ({ url }) => ({
      body: { unit_id: url.pathname.split('/')[3], bookmarks: [], highlights: [] },
    }),
  },
];

/** Called by src/test/setup.ts after every test: a request nobody mocked fails the test. */
export function assertNoUnmatchedRequests(): void {
  if (unmatched.length) {
    const list = unmatched.splice(0).join(', ');
    throw new Error(`Unmatched API request(s): ${list}`);
  }
}

/** E100 / E101 answered from the test's own per-source routes (`/api/sources/{id}/search|latest`), one line each. */
function manySources(
  url: URL,
  kind: string,
  find: (at: URL) => MockRoute | undefined,
  missing: string[],
  calls: Call[],
): Response {
  const answer = async (id: string): Promise<string> => {
    const at = new URL(url.href);
    at.pathname = `/api/sources/${id}/${kind}`;
    at.searchParams.delete('source');
    at.searchParams.set('page', '1');
    calls.push({ method: 'GET', path: at.pathname, url: at, body: undefined }); // what each source was asked
    const route = find(at);
    if (!route) missing.push(`GET ${at.pathname}${at.search}`);
    await route?.wait;
    const result = route?.handler?.({ body: undefined, url: at }) ?? {};
    const status = result.status ?? route?.status ?? 200;
    const body = 'body' in result ? result.body : route?.body;
    return `${JSON.stringify({ source_id: id, status, [status < 400 ? 'data' : 'problem']: body })}\n`;
  };
  const stream = new ReadableStream<Uint8Array>({
    async start(out) {
      const encoder = new TextEncoder();
      await Promise.all(
        url.searchParams.getAll('source').map(async (id) => out.enqueue(encoder.encode(await answer(id)))),
      );
      out.close();
    },
  });
  return new Response(stream, { headers: { 'content-type': 'application/x-ndjson' } });
}

export function mockApi(routes: MockRoute[]): { calls: Call[]; restore(): void } {
  const calls: Call[] = [];
  const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = new URL(
      typeof input === 'string' ? input : input instanceof URL ? input.href : input.url,
      'http://localhost',
    );
    const method = (init?.method ?? 'GET').toUpperCase();
    let body: unknown;
    if (typeof init?.body === 'string') body = JSON.parse(init.body);
    calls.push({ method, path: url.pathname, url, body });
    const find = (at: URL) =>
      [...routes, ...ambientRoutes].find(
        (r) =>
          r.method === method &&
          (typeof r.path === 'string' ? r.path === at.pathname : r.path.test(at.pathname + at.search)),
      );
    const route = find(url);
    const many = /^\/api\/(search|latest)$/.exec(url.pathname);
    if (!route && many) return manySources(url, many[1] as string, find, unmatched, calls);
    if (!route) {
      unmatched.push(`${method} ${url.pathname}${url.search}`);
      throw new TypeError(`Unmatched API request: ${method} ${url.pathname}${url.search}`);
    }
    await route.wait;
    const result = route.handler ? route.handler({ body, url }) : {};
    const status = result.status ?? route.status ?? 200;
    const payload = 'body' in result ? result.body : route.body;
    if (status === 204 || payload === undefined) return new Response(null, { status });
    return new Response(JSON.stringify(payload), {
      status,
      headers: { 'content-type': status >= 400 ? 'application/problem+json' : 'application/json' },
    });
  });
  return { calls, restore: () => spy.mockRestore() };
}

/** A problem+json body as the server sends it. */
export function problem(code: string, status: number, extra: Record<string, unknown> = {}) {
  return { type: 'about:blank', title: code, status, code, detail: code, ...extra };
}
