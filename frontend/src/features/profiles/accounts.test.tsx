import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { SessionState } from '../../api/types';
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

describe('Making an account', () => {
  const open: SessionState = { ...withAccounts(sessionNone), sign_up_open: true };
  const start = async (session = open) => {
    const view = renderWithProviders(<ProfilePickerScreen />, {
      route: '/profiles?next=%2Fshelf',
      path: '/profiles',
      language: 'en',
      session,
      routes: [{ path: '/shelf', element: <p>shelf reached</p> }],
    });
    await screen.findByRole('heading', { name: 'Sign in' });
    return view;
  };
  const fill = async (password: string, again = password) => {
    await userEvent.click(screen.getByRole('button', { name: 'Create an account' }));
    await userEvent.type(screen.getByLabelText('Your name'), 'نورة');
    await userEvent.type(screen.getByLabelText('Username'), 'noura');
    await userEvent.type(screen.getByLabelText('Password'), password);
    await userEvent.type(screen.getByLabelText('Repeat the password'), again);
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }));
  };

  it('is offered only while the owner allows it', async () => {
    mockApi([list()]);
    await start(withAccounts(sessionNone));
    expect(screen.queryByRole('button', { name: 'Create an account' })).not.toBeInTheDocument();
  });

  it('creates the account and goes straight in', async () => {
    const password = randomPassword();
    const api = mockApi([
      list(),
      { method: 'POST', path: '/api/accounts/sign-up', status: 201, body: withAccounts(sessionFor(member)) },
    ]);
    const { queryClient } = await start();
    await fill(password);
    await screen.findByText('shelf reached');
    expect(api.calls.find((c) => c.method === 'POST')?.body).toEqual({
      name: 'نورة',
      username: 'noura',
      password,
      ui_language: 'en',
      client_label: 'Desktop',
    });
    expect(cached(queryClient)).not.toContain(password);
  });

  it('catches a mistyped password before sending anything', async () => {
    const api = mockApi([list()]);
    await start();
    await fill(randomPassword(), randomPassword());
    expect(screen.getByText("The two passwords don't match.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('a taken username is said at the username, and the rest stays', async () => {
    const password = randomPassword();
    mockApi([
      list(),
      { method: 'POST', path: '/api/accounts/sign-up', status: 409, body: problem('USERNAME_TAKEN', 409) },
    ]);
    await start();
    await fill(password);
    expect(await screen.findByText('This username is taken. Choose another.')).toBeInTheDocument();
    expect(screen.getByLabelText('Your name')).toHaveValue('نورة');
    expect(screen.getByLabelText('Password')).toHaveValue(password);
  });
});
