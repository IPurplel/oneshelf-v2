import { ApiError, api } from './client';
import type { Problem, SearchPage } from './types';

type Line =
  | { source_id: string; status: 200; data: SearchPage }
  | { source_id: string; status: number; problem: Problem };

interface Waiting {
  sourceId: string;
  resolve(page: SearchPage): void;
  reject(error: unknown): void;
}
interface Batch {
  waiting: Waiting[];
  /** callers that still want their answer; the stream is dropped when none is left */
  wanted: number;
  abort: AbortController;
}

/** The answers of one NDJSON stream, line by line as they arrive. */
async function* readLines(response: Response): AsyncGenerator<Line> {
  if (!response.body) return;
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let rest = '';
  for (;;) {
    const { done, value } = await reader.read();
    rest += done ? decoder.decode() : decoder.decode(value, { stream: true });
    const lines = rest.split('\n');
    rest = done ? '' : (lines.pop() ?? '');
    for (const line of lines) if (line) yield JSON.parse(line) as Line;
    if (done) return;
  }
}

async function run(path: string, query: Record<string, string | string[]>, batch: Batch): Promise<void> {
  const open = new Map(batch.waiting.map((w) => [w.sourceId, w]));
  let failure: unknown = new ApiError(0, 'NETWORK', '', null); // a stream that ends early lost its connection
  try {
    const response = await api.stream(path, {
      query: { ...query, source: [...open.keys()] },
      signal: batch.abort.signal,
    });
    for await (const line of readLines(response)) {
      const waiting = open.get(line.source_id);
      open.delete(line.source_id);
      if ('data' in line) waiting?.resolve(line.data);
      else
        waiting?.reject(
          new ApiError(line.status, line.problem.code, line.problem.detail ?? '', line.problem),
        );
    }
  } catch (error) {
    if (error instanceof ApiError || (error instanceof DOMException && error.name === 'AbortError'))
      failure = error;
  }
  for (const waiting of open.values()) waiting.reject(failure);
}

const batches = new Map<string, Batch>();

/**
 * Page 1 of a search (E20) or of a "latest" list (E43) for one source. Calls made together (one per section on the
 * screen) travel over ONE connection (E100, E101): a browser has six for the whole app, and a dozen slow sites
 * would leave none for covers or the next tap. A call made alone uses the source's own endpoint.
 */
function firstPage(
  kind: 'search' | 'latest',
  sourceId: string,
  query: Record<string, string | string[]>,
  signal: AbortSignal,
): Promise<SearchPage> {
  const key = `${kind} ${JSON.stringify(query)}`;
  let batch = batches.get(key);
  if (!batch) {
    const created: Batch = { waiting: [], wanted: 0, abort: new AbortController() };
    batch = created;
    batches.set(key, created);
    // a macrotask: every section mounted by the same render has asked by then
    setTimeout(() => {
      if (batches.get(key) === created) batches.delete(key);
      const only = created.waiting.length === 1 ? created.waiting[0] : undefined;
      if (created.wanted === 0) return;
      if (only) {
        api
          .get<SearchPage>(`/api/sources/${only.sourceId}/${kind}`, {
            query: { ...query, page: 1 },
            signal: created.abort.signal,
          })
          .then(only.resolve, only.reject);
      } else void run(`/api/${kind}`, query, created);
    }, 0);
  }
  const mine = batch;
  mine.wanted += 1;
  return new Promise<SearchPage>((resolve, reject) => {
    mine.waiting.push({ sourceId, resolve, reject });
    signal.addEventListener(
      'abort',
      () => {
        mine.wanted -= 1;
        if (mine.wanted === 0) {
          mine.abort.abort();
          // whoever asks next, even in this same tick, needs a connection that is not already cut
          if (batches.get(key) === mine) batches.delete(key);
        }
        reject(new DOMException('aborted', 'AbortError'));
      },
      { once: true },
    );
  });
}

export function fetchSearch(
  sourceId: string,
  q: string,
  page: number,
  langs: string[],
  signal: AbortSignal,
): Promise<SearchPage> {
  // a pasted link belongs to one source and is not part of a many-source search
  if (page === 1 && !/^https?:\/\//i.test(q))
    return firstPage('search', sourceId, { q, lang: langs }, signal);
  return api.get<SearchPage>(`/api/sources/${sourceId}/search`, { query: { q, page, lang: langs }, signal });
}

export function fetchLatest(sourceId: string, page: number, signal: AbortSignal): Promise<SearchPage> {
  if (page === 1) return firstPage('latest', sourceId, {}, signal);
  return api.get<SearchPage>(`/api/sources/${sourceId}/latest`, { query: { page }, signal });
}
