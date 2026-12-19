import { ApiError } from './client';
import type { Problem } from './types';

export interface UploadOptions {
  url: string;
  file: Blob;
  /** upload progress in bytes (`xhr.upload.onprogress`; fetch cannot report it) */
  onProgress?: (loaded: number, total: number) => void;
  signal?: AbortSignal;
}

const abortError = () => new DOMException('The upload was cancelled.', 'AbortError');

/** PUT a file as the raw request body (E54) with a determinate progress callback. Resolves with the JSON answer;
 * a problem+json body becomes an `ApiError` (so `reason` of IMPORT_INVALID is on `error.body`), a cancelled upload
 * rejects with an `AbortError`, a dropped connection with a NETWORK `ApiError`. Raw server text is never kept. */
export function uploadFile<T>({ url, file, onProgress, signal }: UploadOptions): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError());
      return;
    }
    const xhr = new XMLHttpRequest();
    const onAbortSignal = () => xhr.abort();
    const done = () => signal?.removeEventListener('abort', onAbortSignal);
    xhr.open('PUT', url);
    xhr.setRequestHeader('accept', 'application/json');
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded, event.total);
    };
    xhr.onload = () => {
      done();
      const isJson = (xhr.getResponseHeader('content-type') ?? '').includes('json');
      let body: unknown;
      if (isJson) {
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          body = undefined;
        }
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body as T);
        return;
      }
      const problem = body as Problem | undefined;
      if (problem && typeof problem.code === 'string')
        reject(new ApiError(xhr.status, problem.code, problem.detail ?? '', problem));
      else reject(new ApiError(xhr.status, 'INTERNAL', '', null));
    };
    xhr.onerror = () => {
      done();
      reject(new ApiError(0, 'NETWORK', '', null));
    };
    xhr.onabort = () => {
      done();
      reject(abortError());
    };
    signal?.addEventListener('abort', onAbortSignal, { once: true });
    xhr.send(file);
  });
}
