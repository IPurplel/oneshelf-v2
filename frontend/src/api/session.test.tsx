import { screen } from '@testing-library/react';
import { mockApi, owner, renderWithProviders, sessionFor } from '../test';
import { useSession } from './session';

function Name() {
  return <p>{useSession().data?.profile?.name ?? 'nobody yet'}</p>;
}
const route = { method: 'GET' as const, path: '/api/session', body: sessionFor(owner) };

describe('useSession', () => {
  afterEach(() => {
    window.__session = undefined;
  });

  it('uses the answer the page started early, once', async () => {
    const api = mockApi([route]);
    window.__session = Promise.resolve(new Response(JSON.stringify(sessionFor(owner))));
    renderWithProviders(<Name />);
    expect(await screen.findByText(owner.name)).toBeInTheDocument();
    expect(api.calls.filter((c) => c.path === '/api/session')).toHaveLength(0);
    expect(window.__session).toBeUndefined();
  });

  it('asks again when the early answer failed', async () => {
    const api = mockApi([route]);
    window.__session = Promise.resolve(new Response(null, { status: 503 }));
    renderWithProviders(<Name />);
    expect(await screen.findByText(owner.name)).toBeInTheDocument();
    expect(api.calls.filter((c) => c.path === '/api/session')).toHaveLength(1);
  });
});
