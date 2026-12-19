import { useQuery } from '@tanstack/react-query';
import { screen, waitFor } from '@testing-library/react';
import { useLocation } from 'react-router';
import { api } from '../api/client';
import {
  member,
  mockApi,
  owner,
  problem,
  renderWithProviders,
  sessionFor,
  sessionLocked,
  sessionNone,
  sessionSetup,
} from '../test';
import { RequireProfile } from './RequireProfile';

function Where() {
  const loc = useLocation();
  return <p data-testid="where">{`${loc.pathname}${loc.search}`}</p>;
}
const sinks = [
  { path: '/setup', element: <Where /> },
  { path: '/profiles', element: <Where /> },
];
function Fetches({ path }: { path: string }) {
  useQuery({ queryKey: [path], queryFn: () => api.get(path), retry: false });
  return <p>inside</p>;
}
const guarded = (
  <RequireProfile>
    <p>inside</p>
  </RequireProfile>
);

describe('RequireProfile', () => {
  it('renders children when a profile is selected', () => {
    renderWithProviders(guarded, { session: sessionFor(member), routes: sinks });
    expect(screen.getByText('inside')).toBeInTheDocument();
  });

  it('redirects to /setup when setup is required', async () => {
    renderWithProviders(guarded, { session: sessionSetup, routes: sinks, route: '/shelf' });
    expect(await screen.findByTestId('where')).toHaveTextContent('/setup');
  });

  it('redirects to the picker with next when there is no profile', async () => {
    renderWithProviders(guarded, { session: sessionNone, routes: sinks, route: '/works/w1?x=1' });
    expect(await screen.findByTestId('where')).toHaveTextContent('/profiles?next=%2Fworks%2Fw1%3Fx%3D1');
  });

  it('redirects a PIN-locked owner session to unlock', async () => {
    renderWithProviders(guarded, { session: sessionLocked, routes: sinks, route: '/shelf' });
    expect(await screen.findByTestId('where')).toHaveTextContent(
      `/profiles?unlock=${owner.id}&next=%2Fshelf`,
    );
  });

  it('fetches the session when it is not cached', async () => {
    mockApi([{ method: 'GET', path: '/api/session', body: sessionFor(owner) }]);
    renderWithProviders(guarded, { routes: sinks });
    expect(await screen.findByText('inside')).toBeInTheDocument();
  });

  it('redirects when a query fails with PIN_REQUIRED', async () => {
    mockApi([
      {
        method: 'GET',
        path: '/api/me',
        status: 401,
        body: problem('PIN_REQUIRED', 401, { profile_id: owner.id }),
      },
    ]);
    renderWithProviders(
      <RequireProfile>
        <Fetches path="/api/me" />
      </RequireProfile>,
      { session: sessionFor(owner), routes: sinks, route: '/settings' },
    );
    await waitFor(() =>
      expect(screen.getByTestId('where')).toHaveTextContent(`/profiles?unlock=${owner.id}&next=%2Fsettings`),
    );
  });

  it('redirects to the picker on PROFILE_REQUIRED from a query', async () => {
    mockApi([{ method: 'GET', path: '/api/shelf', status: 401, body: problem('PROFILE_REQUIRED', 401) }]);
    renderWithProviders(
      <RequireProfile>
        <Fetches path="/api/shelf" />
      </RequireProfile>,
      { session: sessionFor(member), routes: sinks, route: '/shelf' },
    );
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/profiles?next=%2Fshelf'));
  });
});
