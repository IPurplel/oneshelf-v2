import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useBookResource } from './useBookResource';

const preparing = { status: 'preparing', received_bytes: 1, total_bytes: 9 };

function poll(fetcher: () => Promise<unknown>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return renderHook(() => useBookResource(['book'], fetcher), { wrapper });
}

describe('useBookResource', () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  it('asks again soon at first, then once a second at most', async () => {
    const at: number[] = [];
    const start = Date.now();
    poll(async () => {
      at.push(Date.now() - start);
      return preparing;
    });
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(at[1]).toBeLessThanOrEqual(150);
    const gaps = at.slice(1).map((t, i) => t - (at[i] ?? 0));
    expect(gaps).toEqual([...gaps].sort((a, b) => a - b)); // it only slows down
    expect(Math.max(...gaps)).toBeLessThanOrEqual(1100);
    expect(at.length).toBeLessThanOrEqual(14); // a long download costs hardly more than one question a second
  });

  it('stops once the answer is there', async () => {
    let calls = 0;
    const { result } = poll(async () => (++calls < 3 ? preparing : { ready: true }));
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(result.current.data).toEqual({ ready: true });
    expect(calls).toBe(3);
  });
});
