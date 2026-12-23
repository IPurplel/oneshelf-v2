import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Profile } from '../../api/types';
import {
  friend,
  member,
  mockApi,
  owner,
  personOf,
  problem,
  randomPassword,
  renderWithProviders,
  sessionFor,
  withAccounts,
} from '../../test';
import { axeViolations } from '../../test/axe';
import { AccountRows } from './AccountRows';
import { ProfileSection } from './ProfileSection';
import { ProfilesSection } from './ProfilesSection';

const people = [personOf(owner, 'sara'), personOf(member, 'omar'), personOf(friend, 'fahad')];
const session = (profile: Profile, on = true) =>
  on ? withAccounts(sessionFor(profile)) : sessionFor(profile);
const routes = (profile: Profile, items: object[] = people, on = true) => [
  { method: 'GET' as const, path: '/api/people', body: { items } },
  { method: 'GET' as const, path: '/api/session', body: session(profile, on) },
];
const mount = (profile: Profile, language: 'ar' | 'en' = 'en', on = true) =>
  renderWithProviders(<ProfilesSection />, { language, session: session(profile, on) });
const menu = async (name: string, item: string) => {
  await userEvent.click(await screen.findByRole('button', { name: new RegExp(`Actions for .*${name}`) }));
  await userEvent.click(screen.getByRole('menuitem', { name: item }));
};

describe('People someone added', () => {
  it('shows usernames, says the list is private, and marks who adds their family', async () => {
    mockApi(routes(owner));
    mount(owner);
    const rows = await screen.findAllByRole('listitem');
    expect(screen.getByText('Only you see this list.')).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText('omar')).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText('Can add their own family')).toBeInTheDocument();
  });

  it('the owner closes sign-up, and sees who made their own account', async () => {
    const api = mockApi([
      ...routes(owner, [personOf(owner, 'sara'), { ...personOf(member, 'omar'), self_created: true }]),
      { method: 'PUT', path: '/api/accounts/sign-up', handler: ({ body }) => ({ body }) },
    ]);
    renderWithProviders(<ProfilesSection />, {
      language: 'en',
      session: { ...session(owner), sign_up_open: true },
    });
    expect(await screen.findByText('Created their own account')).toBeInTheDocument();
    const toggle = screen.getByRole('switch', { name: /People can create accounts themselves/ });
    expect(toggle).toBeChecked();
    await userEvent.click(toggle);
    await vi.waitFor(() => expect(toggle).not.toBeChecked());
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ open: false });
  });

  it('the owner adds a friend who may add their family', async () => {
    const password = randomPassword();
    const api = mockApi([
      ...routes(owner),
      { method: 'POST', path: '/api/profiles', status: 201, body: personOf(friend, 'fahad') },
    ]);
    mount(owner);
    await userEvent.click(await screen.findByRole('button', { name: 'Add a person' }));
    const sheet = await screen.findByRole('dialog', { name: 'New person' });
    await userEvent.type(within(sheet).getByLabelText('Name'), 'فهد');
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add' }));
    expect(within(sheet).getByText(/A username has 2 to 30/)).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'POST')).toBe(false);
    await userEvent.type(within(sheet).getByLabelText('Username'), 'fahad');
    await userEvent.type(within(sheet).getByLabelText('First password'), password);
    await userEvent.click(within(sheet).getByRole('switch', { name: /Can add their own family/ }));
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'POST')).toBe(true));
    expect(api.calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      name: 'فهد',
      username: 'fahad',
      password,
      can_add_people: true,
    });
  });

  it('a friend sees an empty list of their own and cannot hand the permission on', async () => {
    mockApi(routes(friend, []));
    mount(friend);
    expect(await screen.findByText('You have not added anyone yet.')).toBeInTheDocument();
    expect(screen.queryByRole('switch')).not.toBeInTheDocument(); // sign-up is the owner's
    await userEvent.click(screen.getByRole('button', { name: 'Add a person' }));
    const sheet = await screen.findByRole('dialog');
    expect(within(sheet).queryByRole('switch')).not.toBeInTheDocument();
  });

  it('gives someone a new password and says it signs them out', async () => {
    const password = randomPassword();
    const api = mockApi([
      ...routes(owner),
      { method: 'PUT', path: `/api/people/${member.id}/account`, body: personOf(member, 'omar') },
    ]);
    mount(owner);
    await menu(member.name, 'Username and password');
    const sheet = await screen.findByRole('dialog');
    expect(within(sheet).getByText('A new password signs them out everywhere.')).toBeInTheDocument();
    await userEvent.type(within(sheet).getByLabelText(/New password/), password);
    await userEvent.click(within(sheet).getByRole('button', { name: 'Save' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ password });
  });

  it('deleting a friend warns that their family goes too', async () => {
    mockApi(routes(owner));
    mount(owner);
    await menu(friend.name, 'Delete profile');
    expect(await screen.findByText(/so are the accounts they added for their family/)).toBeInTheDocument();
  });

  it('asks for the password again before showing the list', async () => {
    let verified = false;
    const password = randomPassword();
    const api = mockApi([
      {
        method: 'GET',
        path: '/api/people',
        handler: () =>
          verified
            ? { body: { items: [personOf(member, 'omar')] } }
            : { status: 401, body: problem('PASSWORD_REQUIRED', 401, { profile_id: friend.id }) },
      },
      {
        method: 'POST',
        path: '/api/me/verify-password',
        handler: () => {
          verified = true;
          return { status: 204 };
        },
      },
    ]);
    mount(friend);
    await userEvent.type(await screen.findByLabelText('Password'), password);
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }));
    expect(await screen.findByText('omar')).toBeInTheDocument();
    expect(api.calls.find((c) => c.method === 'POST')?.body).toEqual({ password });
  });

  it('the owner turns accounts on with their own username and password', async () => {
    const password = randomPassword();
    const api = mockApi([
      ...routes(owner, [personOf(owner), personOf(member)], false),
      { method: 'PUT', path: '/api/me/account', body: personOf(owner, 'sara') },
    ]);
    mount(owner, 'en', false);
    expect(screen.queryByText('Only you see this list.')).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: 'Turn on' }));
    const dialog = await screen.findByRole('dialog', { name: 'Your account' });
    await userEvent.type(within(dialog).getByLabelText('Username'), 'sara');
    await userEvent.type(within(dialog).getByLabelText('Password'), password);
    await userEvent.type(within(dialog).getByLabelText('Repeat the password'), password);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Turn on accounts' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
      username: 'sara',
      new_password: password,
    });
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(routes(owner));
    const { container } = mount(owner, language);
    await screen.findAllByRole('listitem');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('My own account', () => {
  it.each([true, false])('says when the account was created (accounts on: %s)', async (on) => {
    mockApi([{ method: 'GET', path: '/api/me/account', body: personOf(member, 'omar') }]);
    renderWithProviders(<ProfileSection profile={member} />, {
      language: 'en',
      session: session(member, on),
    });
    const line = await screen.findByText(/Account created .*December 2, 2026.*\d:\d\d/);
    expect(line).toHaveAttribute('datetime', member.created_at);
    expect(screen.queryAllByText('omar')).toHaveLength(on ? 1 : 0);
  });

  it('signs out of this device', async () => {
    const api = mockApi([
      { method: 'GET', path: '/api/me/account', body: personOf(member, 'omar') },
      { method: 'DELETE', path: `/api/accounts/device/${member.id}`, status: 204 },
    ]);
    renderWithProviders(<AccountRows profile={member} />, {
      language: 'en',
      session: session(member),
      routes: [{ path: '/profiles', element: <p>picker reached</p> }],
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out of this device' }));
    expect(await screen.findByText('picker reached')).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true);
  });

  it('someone without a password is not offered a way out they cannot come back from', async () => {
    mockApi([{ method: 'GET', path: '/api/me/account', body: personOf(member) }]);
    renderWithProviders(<AccountRows profile={member} />, { language: 'en', session: session(member) });
    expect(await screen.findByRole('button', { name: 'Choose' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sign out of this device' })).not.toBeInTheDocument();
  });
});
