import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { keys } from '../../api/keys';
import { mockApi } from '../../test';
import { useMarkWorkNotificationsRead } from './hooks';

describe('useMarkWorkNotificationsRead (E66)', () => {
  it('marking a work read invalidates the inbox and the Following list but not E61', async () => {
    const { restore } = mockApi([{ method: 'POST', path: '/api/notifications/read', body: { unread: 0 } }]);
    try {
      const qc = new QueryClient();
      const spy = vi.spyOn(qc, 'invalidateQueries');
      const wrapper = ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={qc}>{children}</QueryClientProvider>
      );
      const { result } = renderHook(() => useMarkWorkNotificationsRead('w1'), { wrapper });
      await act(async () => {
        result.current.mutate();
      });
      await waitFor(() => expect(result.current.isSuccess).toBe(true));
      const invalidated = spy.mock.calls.map((c) => (c[0] as { queryKey: unknown }).queryKey);
      expect(invalidated).toContainEqual(keys.follows.summary);
      expect(invalidated).toContainEqual(keys.notifications.all);
      expect(invalidated).toContainEqual(keys.follows.list);
      expect(invalidated).not.toContainEqual(keys.follows.work('w1'));
      expect(invalidated).not.toContainEqual(keys.follows.all);
    } finally {
      restore();
    }
  });
});
