import type { ErrorCode, Problem } from './types';

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: ErrorCode | 'NETWORK',
    public detail: string,
    public body: Problem | null,
  ) {
    super(`${code}`);
    this.name = 'ApiError';
  }
}

type QueryValue = string | number | string[] | undefined;
interface GetOptions {
  query?: Record<string, QueryValue>;
  signal?: AbortSignal;
}

function withQuery(path: string, query?: Record<string, QueryValue>): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined) continue;
    if (Array.isArray(value)) for (const item of value) params.append(key, item);
    else params.append(key, String(value));
  }
  const text = params.toString();
  if (!text) return path;
  return `${path}${path.includes('?') ? '&' : '?'}${text}`;
}

async function toApiError(response: Response): Promise<ApiError> {
  const type = response.headers.get('content-type') ?? '';
  if (type.includes('json')) {
    try {
      const body = (await response.json()) as Problem;
      if (body && typeof body.code === 'string')
        return new ApiError(response.status, body.code, body.detail ?? '', body);
    } catch {
      // fall through: unreadable body
    }
  }
  // Never surface a proxy's or server's raw text (ARCHITECTURE §9).
  return new ApiError(response.status, 'INTERNAL', '', null);
}

async function send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  const headers: Record<string, string> = { accept: 'application/json' };
  const init: RequestInit = { method, credentials: 'same-origin', headers, signal: signal ?? null };
  if (body !== undefined) {
    headers['content-type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'NETWORK', '', null);
  }
  if (!response.ok) throw await toApiError(response);
  return response;
}

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await send(method, path, body, signal);
  if (response.status === 204) return undefined as T;
  const type = response.headers.get('content-type') ?? '';
  if (!type.includes('json')) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  get<T>(path: string, opts: GetOptions = {}): Promise<T> {
    return request<T>('GET', withQuery(path, opts.query), undefined, opts.signal);
  },
  /** The raw answer of a GET whose body is read as it arrives (multiSource.ts). */
  stream(path: string, opts: GetOptions = {}): Promise<Response> {
    return send('GET', withQuery(path, opts.query), undefined, opts.signal);
  },
  post<T>(path: string, body?: unknown): Promise<T> {
    return request<T>('POST', path, body);
  },
  put<T>(path: string, body?: unknown): Promise<T> {
    return request<T>('PUT', path, body);
  },
  patch<T>(path: string, body?: unknown): Promise<T> {
    return request<T>('PATCH', path, body);
  },
  /** DELETE; resolves to the JSON body when the server sends one (E63's undo window), else undefined. */
  del<T = void>(path: string): Promise<T> {
    return request<T>('DELETE', path);
  },
  /** Fire-and-forget write that survives page hide (progress). Errors are swallowed. */
  beacon(path: string, method: 'PUT', body: unknown): void {
    try {
      void fetch(path, {
        method,
        credentials: 'same-origin',
        keepalive: true,
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
      }).catch(() => {});
    } catch {
      // ignore
    }
  },
};

export const coverUrl = (coverId: string): string => `/api/covers/${coverId}`;
