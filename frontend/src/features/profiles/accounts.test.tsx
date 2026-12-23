import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RequireProfile } from '../../app/RequireProfile';
import {
  friend,
  member,
  mockApi,
  personOf,
  problem,
  randomPassword,
  renderWithProviders,
  sessionFor,
  sessionNone,
  withAccounts,
} from '../../test';
import { axeViolations } from '../../test/axe';
import ProfilePickerScreen from './ProfilePickerScreen';

const list = (...items: object[]) => ({ method: 'GET' as const, path: '/api/profiles', body: { items } });
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<ProfilePickerScreen />, {
    route: '/profiles?next=%2Fshelf',
    path: '/profiles',
    language,
    session: withAccounts(sessionNone),
    routes: [{ path: '/shelf', element: <p>shelf reached</p> }],
  });
const cached = (client: { getMutationCache: () => { getAll: () => { state: object }[] } }) =>
  JSON.stringify(
    client
      .getMutationCache()
      .getAll()
      .map((m) => m.state),
  );

describe('Sign-in', () => {
  it('a new device shows the sign-in form and names nobody', async () => {
    mockApi([list()]);
    mount();
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password');
    expect(screen.queryByRole('button', { name: 'Back' })).not.toBeInTheDocument();
  });

  it('signs in, goes on, and leaves no password behind', async () => {
    const password = randomPassword();
    const api = mockApi([
      list(),
      { method: 'POST', path: '/api/accounts/sign-in', body: withAccounts(sessionFor(member)) },
    ]);
    const { queryClient } = mount();
    await userEvent.type(await screen.findByLabelText('Username'), ' omar ');
    await userEvent.type(screen.getByLabelText('Password'), password);
    await userEvent.keyboard('{Enter}');
    await screen.findByText('shelf reached');
    expect(api.calls.find((c) => c.method === 'POST')?.body).toEqual({
      username: 'omar',
      password,
      client_label: 'Desktop',
    });
    expect(cached(queryClient)).not.toContain(password);
  });

  it('a wrong password is explained, cleared, and the username stays', async () => {
    mockApi([
      list(),
      {
        method: 'POST',
        path: '/api/accounts/sign-in',
        status: 401,
        body: problem('SIGN_IN_FAILED', 401),
      },
    ]);
    mount();
    await userEvent.type(await screen.findByLabelText('Username'), 'omar');
    await userEvent.type(screen.getByLabelText('Password'), randomPassword());
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong username or password.');
    expect(screen.getByLabelText('Password')).toHaveValue('');
    expect(screen.getByLabelText('Username')).toHaveValue('omar');
  });

  it('a known device lists its own people and offers another account', async () => {
    mockApi([list(member)]);
    mount();
    expect(await screen.findByRole('button', { name: /Omar/ })).toBeInTheDocument();
    expect(screen.getByText(/Only the people who signed in on this device/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Sign in with another account' }));
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    expect(await screen.findByRole('button', { name: /Omar/ })).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi([list()]);
    const { container } = mount(language);
    await screen.findByRole('heading', { level: 1 });
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('A password someone else chose', () => {
  it('is replaced before the app opens', async () => {
    const [old, fresh] = [randomPassword(), randomPassword()];
    let changed = false;
    const session = () => ({ ...withAccounts(sessionFor(friend)), password_change_required: !changed });
    const api = mockApi([
      { method: 'GET', path: '/api/session', handler: () => ({ body: session() }) },
      { method: 'GET', path: '/api/me/account', body: personOf(friend, 'fahad') },
      {
        method: 'PUT',
        path: '/api/me/account',
        handler: () => {
          changed = true;
          return { body: personOf(friend, 'fahad') };
        },
      },
    ]);
    renderWithProviders(
      <RequireProfile>
        <p>inside</p>
      </RequireProfile>,
      { session: session(), language: 'en' },
    );
    expect(await screen.findByRole('heading', { name: 'Choose your own password' })).toBeInTheDocument();
    expect(screen.queryByText('inside')).not.toBeInTheDocument();
    await userEvent.type(await screen.findByLabelText('Current password'), old);
    await userEvent.type(screen.getByLabelText('New password'), fresh);
    await userEvent.type(screen.getByLabelText('Repeat the password'), `${fresh}x`);
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(screen.getByText("The two passwords don't match.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'PUT')).toBe(false);
    await userEvent.type(screen.getByLabelText('Repeat the password'), '{Backspace}');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByText('inside')).toBeInTheDocument();
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
      current_password: old,
      new_password: fresh,
    });
    await waitFor(() => expect(changed).toBe(true));
  });
});
