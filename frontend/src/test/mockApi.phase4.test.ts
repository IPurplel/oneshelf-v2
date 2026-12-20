import { describe, expect, it } from 'vitest';
import { mockApi } from './mockApi';

// Phase 4 mounts a follow summary in the shell and a follow panel on the work page; tests that do not care
// about follows get empty answers instead of an "unmatched request" failure.
describe('mockApi ambient phase-4 answers', () => {
  it('answers the follow summary and a work follow view when a test did not mock them', async () => {
    const { calls, restore } = mockApi([]);
    try {
      const summary = await (await fetch('/api/follows/summary')).json();
      expect(summary).toEqual({ unread: 0, works: [] });
      const work = await (await fetch('/api/works/w1/follows')).json();
      expect(work).toEqual({ work_id: 'w1', tracks: [] });
      expect(calls.map((c) => c.path)).toEqual(['/api/follows/summary', '/api/works/w1/follows']);
    } finally {
      restore();
    }
  });

  it('an explicit route still wins over the ambient answer', async () => {
    const { restore } = mockApi([
      { method: 'GET', path: '/api/follows/summary', body: { unread: 3, works: [] } },
    ]);
    try {
      expect((await (await fetch('/api/follows/summary')).json()).unread).toBe(3);
    } finally {
      restore();
    }
  });
});
