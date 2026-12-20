import { ApiError } from './client';
import { uploadFile } from './upload';

class FakeXhr {
  static last: FakeXhr;
  method = '';
  url = '';
  body: unknown;
  headers: Record<string, string> = {};
  status = 0;
  responseText = '';
  responseType = '';
  aborted = false;
  upload: { onprogress: ((e: { lengthComputable: boolean; loaded: number; total: number }) => void) | null } =
    {
      onprogress: null,
    };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  constructor() {
    FakeXhr.last = this;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader(k: string, v: string) {
    this.headers[k] = v;
  }
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  getResponseHeader(name: string): string | null {
    return name.toLowerCase() === 'content-type' ? 'application/json' : null;
  }
  finish(status: number, body: unknown) {
    this.status = status;
    this.responseText = JSON.stringify(body);
    this.onload?.();
  }
}

beforeEach(() => {
  vi.stubGlobal('XMLHttpRequest', FakeXhr);
});
afterEach(() => vi.unstubAllGlobals());

const file = new Blob(['x'.repeat(10)]);

describe('uploadFile', () => {
  it('PUTs the raw blob and reports progress', async () => {
    const seen: number[][] = [];
    const promise = uploadFile<{ id: string }>({
      url: '/api/files/imports?name=a.cbz',
      file,
      onProgress: (loaded, total) => seen.push([loaded, total]),
    });
    const xhr = FakeXhr.last;
    expect(xhr.method).toBe('PUT');
    expect(xhr.body).toBe(file);
    xhr.upload.onprogress?.({ lengthComputable: true, loaded: 4, total: 10 });
    xhr.finish(202, { id: 'j1' });
    await expect(promise).resolves.toEqual({ id: 'j1' });
    expect(seen).toEqual([[4, 10]]);
  });

  it('turns a problem body into an ApiError with its reason', async () => {
    const promise = uploadFile({ url: '/x', file });
    FakeXhr.last.finish(422, { code: 'IMPORT_INVALID', status: 422, detail: '', reason: 'bad_zip' });
    const error = (await promise.catch((e) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.code).toBe('IMPORT_INVALID');
    expect(error.body?.reason).toBe('bad_zip');
  });

  it('aborting rejects with an AbortError and aborts the request', async () => {
    const controller = new AbortController();
    const promise = uploadFile({ url: '/x', file, signal: controller.signal });
    controller.abort();
    await expect(promise).rejects.toMatchObject({ name: 'AbortError' });
    expect(FakeXhr.last.aborted).toBe(true);
  });

  it('a network failure is a NETWORK ApiError', async () => {
    const promise = uploadFile({ url: '/x', file });
    FakeXhr.last.onerror?.();
    await expect(promise).rejects.toMatchObject({ code: 'NETWORK' });
  });

  it('an unreadable error body is INTERNAL, never raw text', async () => {
    const promise = uploadFile({ url: '/x', file });
    const xhr = FakeXhr.last;
    xhr.status = 502;
    xhr.responseText = '<html>bad gateway</html>';
    xhr.getResponseHeader = () => 'text/html';
    xhr.onload?.();
    await expect(promise).rejects.toMatchObject({ code: 'INTERNAL' });
  });
});
