import { QueryClient } from '@tanstack/react-query';
import { keys } from '../../api/keys';
import { mockApi } from '../../test';
import { READER_CONTEXT_STALE_MS, readerContextQuery } from '../reader/readerApi';
import { resetWarmed, warmUnit } from './prefetch';

describe('warmUnit', () => {
  beforeEach(resetWarmed);

  it('fetches E29 once per unit and leaves fresh data a reader query can reuse', async () => {
    const api = mockApi([{ method: 'GET', path: '/api/reader/units/u-1', body: { unit: { id: 'u-1' } } }]);
    const client = new QueryClient();
    warmUnit(client, 'u-1');
    warmUnit(client, 'u-1');
    await vi.waitFor(() => expect(client.getQueryData(keys.reader('u-1'))).toBeDefined());
    expect(api.calls).toHaveLength(1);
    // the reader's own useQuery on the same key finds fresh data (default staleTime 30 s): no second request
    await client.fetchQuery({
      queryKey: keys.reader('u-1'),
      queryFn: () => Promise.reject(new Error('no refetch')),
      staleTime: 30_000,
    });
    expect(api.calls).toHaveLength(1);
  });

  it("uses the reader's own query key and staleTime, so the reader reuses the warmed entry without a request", async () => {
    const api = mockApi([{ method: 'GET', path: '/api/reader/units/u-2', body: { unit: { id: 'u-2' } } }]);
    const client = new QueryClient();
    warmUnit(client, 'u-2');
    await vi.waitFor(() => expect(client.getQueryData(keys.reader('u-2'))).toBeDefined());
    const entry = client.getQueryCache().find({ queryKey: keys.reader('u-2') });
    expect(entry?.isStaleByTime(READER_CONTEXT_STALE_MS - 1)).toBe(false);
    expect(readerContextQuery('u-2').staleTime).toBe(READER_CONTEXT_STALE_MS);
    expect(readerContextQuery('u-2').queryKey).toEqual(keys.reader('u-2'));
    await client.ensureQueryData(readerContextQuery('u-2')); // what ReaderRoute's useQuery resolves through
    expect(client.getQueryState(keys.reader('u-2'))?.isInvalidated).toBe(false);
    expect(api.calls).toHaveLength(1);
  });

  it('warms again after the query cache is cleared (profile switch, LATER 4)', async () => {
    const api = mockApi([{ method: 'GET', path: '/api/reader/units/u-3', body: { unit: { id: 'u-3' } } }]);
    const client = new QueryClient();
    warmUnit(client, 'u-3');
    await vi.waitFor(() => expect(client.getQueryData(keys.reader('u-3'))).toBeDefined());
    client.clear();
    warmUnit(client, 'u-3');
    await vi.waitFor(() => expect(client.getQueryData(keys.reader('u-3'))).toBeDefined());
    expect(api.calls).toHaveLength(2);
  });
});
