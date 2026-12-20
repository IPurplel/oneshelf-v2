import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import LiveEvents from './LiveEvents';

const connect = vi.hoisted(() => vi.fn((_onEvent: unknown, _profileId?: string) => vi.fn()));
const session = vi.hoisted(() => ({ data: { profile: { id: 'p1' } } as { profile?: { id: string } } }));
vi.mock('../api/events', async (orig) => ({
  ...(await orig<typeof import('../api/events')>()),
  connectEvents: connect,
}));
vi.mock('../api/session', () => ({ useSession: () => session }));

function mount() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <LiveEvents />
    </QueryClientProvider>,
  );
}

describe('LiveEvents', () => {
  beforeEach(() => connect.mockClear());
  it('connects once per signed-in profile and passes the profile id', () => {
    const { unmount } = mount();
    expect(connect).toHaveBeenCalledTimes(1);
    expect(connect.mock.calls[0]?.[1]).toBe('p1');
    unmount();
  });
  it('does not connect without a profile', () => {
    session.data = {};
    mount();
    expect(connect).not.toHaveBeenCalled();
    session.data = { profile: { id: 'p1' } };
  });
});
