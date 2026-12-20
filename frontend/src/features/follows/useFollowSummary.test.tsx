import { screen } from '@testing-library/react';
import { mockApi, renderWithProviders } from '../../test';
import { useFollowSummary, useNewUnits } from './useFollowSummary';

function Probe({ workId }: { workId: string }) {
  const summary = useFollowSummary();
  const n = useNewUnits(workId);
  return (
    <p>
      unread {summary.data?.unread ?? '-'} new {n}
    </p>
  );
}

describe('useFollowSummary (E67)', () => {
  it('reads the unread count and the new-chapter count of one work', async () => {
    const { calls, restore } = mockApi([
      {
        method: 'GET',
        path: '/api/follows/summary',
        body: { unread: 2, works: [{ work_id: 'w1', new_units: 3 }] },
      },
    ]);
    try {
      renderWithProviders(<Probe workId="w1" />);
      expect(await screen.findByText('unread 2 new 3')).toBeInTheDocument();
      expect(calls.filter((c) => c.path === '/api/follows/summary')).toHaveLength(1);
    } finally {
      restore();
    }
  });

  it('a work without new chapters counts 0', async () => {
    const { restore } = mockApi([]);
    try {
      renderWithProviders(<Probe workId="w9" />);
      expect(await screen.findByText('unread 0 new 0')).toBeInTheDocument();
    } finally {
      restore();
    }
  });
});
