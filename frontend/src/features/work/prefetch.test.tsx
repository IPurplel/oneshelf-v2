import { QueryClient } from '@tanstack/react-query';
import { keys } from '../../api/keys';
import { mockApi } from '../../test';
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
});
