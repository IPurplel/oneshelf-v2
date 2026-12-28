import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/client';
import type { Problem } from '../../api/types';
import { mockApi, problem, renderWithProviders } from '../../test';
import ReaderRoute from './ReaderRoute';
import { context, readerRoutes } from './readerFixtures';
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

  const failing = (error: unknown) => {
    const at: number[] = [];
    const start = Date.now();
    poll(async () => {
      at.push(Date.now() - start);
      if (at.length === 1) return preparing;
      throw error;
    });
    return at;
  };

  it('backs off while the answer is an error, from one second to three', async () => {
    const at = failing(new ApiError(500, 'INTERNAL', '', null));
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    const gaps = at.slice(2).map((t, i) => t - (at[i + 1] ?? 0));
    expect(gaps[0]).toBeGreaterThanOrEqual(1000);
    expect(gaps).toEqual([...gaps].sort((a, b) => a - b));
    expect(gaps.at(-1)).toBeGreaterThanOrEqual(2900);
    expect(gaps.at(-1)).toBeLessThanOrEqual(3100); // once the server is well again, the book opens soon
  });

  it('waits as long as the server asks', async () => {
    const body = problem('SOURCE_RATE_LIMITED', 429, { retry_after: 30 }) as Problem;
    const at = failing(new ApiError(429, 'SOURCE_RATE_LIMITED', '', body));
    await act(() => vi.advanceTimersByTimeAsync(29_000));
    expect(at).toHaveLength(2);
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(at).toHaveLength(3);
  });
});

describe('a book whose preparing fails', () => {
  it.each([
    ['EPUB', 'epub', 'book'],
    ['PDF', 'pages', 'pages'],
  ] as const)('%s: is not asked for again at once', async (_name, kind, path) => {
    let calls = 0;
    mockApi([
      ...readerRoutes({ ctx: context({ kind, page_source: kind === 'pages' ? 'pdf' : null }) }),
      {
        method: 'GET',
        path: `/api/reader/units/u1/${path}`,
        handler: () =>
          ++calls === 1 ? { status: 202, body: preparing } : { status: 500, body: problem('INTERNAL', 500) },
      },
    ]);
    renderWithProviders(<ReaderRoute />, { route: '/read/u1', path: '/read/:unitId', language: 'en' });
    await screen.findByRole('alert');
    await act(() => new Promise((resolve) => setTimeout(resolve, 800)));
    expect(calls).toBe(2);
  });
});
