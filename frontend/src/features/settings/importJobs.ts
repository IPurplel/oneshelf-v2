import { useQueries, useQuery } from '@tanstack/react-query';
import { useRef } from 'react';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { FileJob, FileJobList, SearchPage } from '../../api/types';

const POLL_MS = 1500;
export const isTerminal = (job: FileJob): boolean =>
  job.state === 'done' || job.state === 'failed' || job.state === 'cancelled';

/** E46 (both scopes) for the import jobs this screen started (`ids`). Polls only while one of them is not finished;
 * a job moves from `active` to `finished`, so the newest copy of an id wins. */
export function useImportJobs(ids: string[]): Map<string, FileJob> {
  const pending = useRef(true);
  const results = useQueries({
    queries: (['active', 'finished'] as const).map((scope) => ({
      queryKey: keys.files.jobs(scope),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        api.get<FileJobList>('/api/files/jobs', { query: { scope }, signal }),
      enabled: ids.length > 0,
      refetchInterval: () => (pending.current ? POLL_MS : false),
    })),
  });
  const map = new Map<string, FileJob>();
  for (const result of results)
    for (const job of result.data?.jobs ?? []) {
      const known = map.get(job.id);
      if (!known || known.updated_at <= job.updated_at) map.set(job.id, job);
    }
  pending.current = ids.some((id) => {
    const job = map.get(id);
    return !job || !isTerminal(job);
  });
  return map;
}

/** The works already in "My files", for "add to an existing work". A failure just hides the choice. */
export function useLocalWorks() {
  return useQuery({
    queryKey: ['import', 'local-works'],
    queryFn: ({ signal }) => api.get<SearchPage>('/api/sources/local/search', { query: { q: '' }, signal }),
    retry: false,
    staleTime: 30_000,
  });
}

const REASONS = new Set([
  'bad_magic',
  'type_mismatch',
  'incomplete_upload',
  'drm',
  'invalid_epub',
  'invalid_pdf',
  'missing_pages',
  'unreadable',
  'not_a_local_work',
  'crashed',
  'bad_zip',
  'bad_page',
  'duplicate_name',
  'encrypted',
  'member_too_large',
  'missing_member',
  'nested_archive',
  'no_images',
  'ratio',
  'symlink',
  'too_large',
  'too_many_entries',
  'too_many_pages',
  'unsafe_name',
]);

/** A reason token from `Problem.reason` or a failed job's `error_reason` (older servers: "IMPORT_INVALID:no_images" in
 * `error_code`). Anything else is the generic sentence. */
export function importReasonKey(source: string | null | undefined): string {
  if (!source) return 'other';
  const token = source.includes(':') ? source.slice(source.lastIndexOf(':') + 1) : source;
  return REASONS.has(token) ? token : 'other';
}

/** The reason key of a failed import job: `error_reason` first, then a suffix of `error_code`. */
export const jobReasonKey = (job: FileJob): string => importReasonKey(job.error_reason ?? job.error_code);
