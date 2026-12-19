// Fixture jobs for tests and screenshots: real titles (DESIGN S-5). Never imported by app code.
import type { FileJob } from '../../api/types';

export const job = (over: Partial<FileJob> = {}): FileJob => ({
  id: 'j-1',
  kind: 'download',
  state: 'queued',
  wait_reason: null,
  unit_id: 'u-op-1',
  work_id: 'w-op',
  work_title: 'ون بيس',
  unit_label: 'الفصل 1',
  source_id: '3asq',
  pages_done: null,
  pages_total: null,
  received_bytes: null,
  total_bytes: null,
  attempts: 0,
  next_attempt_at: null,
  error_code: null,
  created_at: '2026-12-19T08:00:00Z',
  updated_at: '2026-12-19T08:00:00Z',
  mine: true,
  requested_by_name: null,
  ...over,
});
