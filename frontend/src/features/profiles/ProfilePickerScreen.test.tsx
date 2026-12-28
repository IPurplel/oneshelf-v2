import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { keys } from '../../api/keys';

import {
  member,
  mockApi,
  otherPin,
  owner,
  problem,
  randomPin,
  renderWithProviders,
  sessionFor,
  sessionLocked,
  sessionNone,
  toArabicIndic,
} from '../../test';
import { axeViolations } from '../../test/axe';
import ProfilePickerScreen from './ProfilePickerScreen';

const profiles = { items: [owner, member] };
const base = [{ method: 'GET', path: '/api/profiles', body: profiles }] as const;

function mount(route: string, language: 'ar' | 'en' = 'en', session = sessionNone) {
  return renderWithProviders(<ProfilePickerScreen />, {
    route,
    path: '/profiles',
    language,
    session,
    routes: [
      { path: '/', element: <p>home reached</p> },
      { path: '/shelf', element: <p>shelf reached</p> },
    ],
  });
}

describe('ProfilePickerScreen', () => {
  it('selecting a member clears the query cache and goes to next', async () => {
    const api = mockApi([...base, { method: 'PUT', path: '/api/session', body: sessionFor(member) }]);
    const view = mount('/profiles?next=%2Fshelf');
    view.queryClient.setQueryData(keys.shelfAll, { stale: 'other profile' });
    await userEvent.click(await screen.findByRole('button', { name: /Omar/ }));
    await screen.findByText('shelf reached');
    const put = api.calls.find((c) => c.method === 'PUT');
    expect(put?.body).toEqual({ profile_id: member.id, client_label: 'Desktop' });
    expect(view.queryClient.getQueryData(keys.shelfAll)).toBeUndefined();
    expect(view.queryClient.getQueryData(keys.session)).toEqual(sessionFor(member));
    expect(localStorage.getItem('oneshelf.ui_language')).toBeNull();
  });

  it('a name that is no longer on this device brings the sign-in form, not a "not found"', async () => {
    let on = false; // the owner turns accounts on while this screen is open
    mockApi([
      { method: 'GET', path: '/api/profiles', handler: () => ({ body: on ? { items: [] } : profiles }) },
      { method: 'GET', path: '/api/session', handler: () => ({ body: { ...sessionNone, accounts_on: on } }) },
      { method: 'PUT', path: '/api/session', status: 404, body: problem('NOT_FOUND', 404) },
    ]);
    mount('/profiles');
    const name = await screen.findByRole('button', { name: /Omar/ });
    on = true;
    await userEvent.click(name);
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('ignores an off-site next and goes home', async () => {
    mockApi([...base, { method: 'PUT', path: '/api/session', body: sessionFor(member) }]);
    mount('/profiles?next=%2F%2Fevil.example');
    await userEvent.click(await screen.findByRole('button', { name: /Omar/ }));
    await screen.findByText('home reached');
  });

  it('opens the PIN dialog for the owner and sends the PIN with E5', async () => {
    const pin = randomPin();
    const api = mockApi([...base, { method: 'PUT', path: '/api/session', body: sessionFor(owner) }]);
    const view = mount('/profiles');
    await userEvent.click(await screen.findByRole('button', { name: /سارة/ }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveAccessibleName("Enter ⁨سارة⁩'s PIN");
    await userEvent.type(screen.getByLabelText('PIN'), pin);
    await userEvent.keyboard('{Enter}');
    await screen.findByText('home reached');
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
      profile_id: owner.id,
      client_label: 'Desktop',
      pin,
    });
    // the PIN is nowhere: not in storage, not in the URL, not in the query cache
    const everything = JSON.stringify([
      { ...localStorage },
      location.href,
      view.queryClient
        .getQueryCache()
        .getAll()
        .map((q) => q.state.data),
      view.queryClient
        .getMutationCache()
        .getAll()
        .map((m) => [m.state.variables, m.state.data]),
    ]);
    expect(everything).not.toContain(pin);
  });

  it('normalises Arabic-Indic digits before sending', async () => {
    const pin = randomPin();
    const api = mockApi([...base, { method: 'PUT', path: '/api/session', body: sessionFor(owner) }]);
    mount('/profiles', 'ar');
    await userEvent.click(await screen.findByRole('button', { name: /سارة/ }));
    await userEvent.type(await screen.findByLabelText('الرمز'), toArabicIndic(pin));
    await userEvent.keyboard('{Enter}');
    await screen.findByText('home reached');
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toMatchObject({ pin });
  });

  it('keypad buttons type digits', async () => {
    const pin = randomPin(4);
    const api = mockApi([...base, { method: 'PUT', path: '/api/session', body: sessionFor(owner) }]);
    mount('/profiles');
    await userEvent.click(await screen.findByRole('button', { name: /سارة/ }));
    for (const d of pin) await userEvent.click(screen.getByRole('button', { name: d }));
    await userEvent.click(screen.getByRole('button', { name: 'Unlock' }));
    await screen.findByText('home reached');
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toMatchObject({ pin });
  });

  it('PIN_INVALID shows the tries left and clears the field', async () => {
    const wrong = randomPin(4);
    mockApi([
      ...base,
      {
        method: 'PUT',
        path: '/api/session',
        status: 401,
        body: problem('PIN_INVALID', 401, { profile_id: owner.id, attempts_left: 2 }),
      },
    ]);
    mount('/profiles');
    await userEvent.click(await screen.findByRole('button', { name: /سارة/ }));
    const field = await screen.findByLabelText('PIN');
    await userEvent.type(field, wrong);
    await userEvent.keyboard('{Enter}');
    expect(await screen.findByText('Wrong PIN. 2 tries left.')).toBeInTheDocument();
    expect(field).toHaveValue('');
  });

  it('a failed attempt leaves no PIN in the mutation cache either', async () => {
    const wrong = randomPin();
    mockApi([
      ...base,
      {
        method: 'PUT',
        path: '/api/session',
        status: 401,
        body: problem('PIN_INVALID', 401, { profile_id: owner.id, attempts_left: 2 }),
      },
    ]);
    const view = mount('/profiles');
    await userEvent.click(await screen.findByRole('button', { name: /سارة/ }));
    await userEvent.type(await screen.findByLabelText('PIN'), wrong);
    await userEvent.keyboard('{Enter}');
    expect(await screen.findByText('Wrong PIN. 2 tries left.')).toBeInTheDocument();
    const cached = JSON.stringify(
      view.queryClient
        .getMutationCache()
        .getAll()
        .map((m) => [m.state.variables, m.state.error]),
    );
    expect(cached).not.toContain(wrong);
    expect(otherPin(wrong)).not.toBe(wrong);
  });

  it('PIN_LOCKED disables input and counts down', async () => {
    const wrong = randomPin(4);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mockApi([
        ...base,
        {
          method: 'PUT',
          path: '/api/session',
          status: 429,
          body: problem('PIN_LOCKED', 429, { profile_id: owner.id, retry_after: 90 }),
        },
      ]);
      mount('/profiles');
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await user.click(await screen.findByRole('button', { name: /سارة/ }));
      await user.type(await screen.findByLabelText('PIN'), wrong);
      await user.keyboard('{Enter}');
      const status = await screen.findByText('Too many wrong tries. Try again in 1:30.');
      expect(status.closest('[aria-live]')).toHaveAttribute('aria-live', 'polite');
      expect(screen.getByLabelText('PIN')).toBeDisabled();
      expect(screen.getByRole('button', { name: '5' })).toBeDisabled();
      await act(async () => {
        vi.advanceTimersByTime(30_000);
      });
      expect(screen.getByText('Too many wrong tries. Try again in 1:00.')).toBeInTheDocument();
      await act(async () => {
        vi.advanceTimersByTime(60_000);
      });
      await waitFor(() => expect(screen.getByLabelText('PIN')).toBeEnabled());
    } finally {
      vi.useRealTimers();
    }
  });

  it('?unlock=<owner> opens the dialog at once; Switch profile closes it', async () => {
    mockApi(base as never);
    mount(`/profiles?unlock=${owner.id}`, 'en', sessionLocked);
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Switch profile' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('shows the owner a Manage profiles link, members none', async () => {
    mockApi(base as never);
    mount('/profiles', 'en', sessionFor(owner));
    expect(await screen.findByRole('link', { name: 'Manage profiles' })).toHaveAttribute(
      'href',
      '/settings/profiles',
    );
  });

  it('hides Manage profiles when nobody is signed in', async () => {
    mockApi(base as never);
    mount('/profiles');
    await screen.findByRole('button', { name: /Omar/ });
    expect(screen.queryByRole('link', { name: 'Manage profiles' })).not.toBeInTheDocument();
  });

  it('redirects to setup when none exists', async () => {
    mockApi([{ method: 'GET', path: '/api/profiles', body: { items: [] } }]);
    renderWithProviders(<ProfilePickerScreen />, {
      route: '/profiles',
      path: '/profiles',
      session: { profile: null, setup_required: true, locked_profile_id: null },
      routes: [{ path: '/setup', element: <p>setup reached</p> }],
    });
    await screen.findByText('setup reached');
  });

  it('arrow keys move focus in visual order (RTL aware)', async () => {
    mockApi(base as never);
    mount('/profiles', 'ar');
    const first = await screen.findByRole('button', { name: /سارة/ });
    first.focus();
    await userEvent.keyboard('{ArrowDown}');
    expect(screen.getByRole('button', { name: /Omar/ })).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}');
    expect(first).toHaveFocus();
  });

  it('shows a lock badge for protected profiles, in both languages', async () => {
    mockApi(base as never);
    mount('/profiles', 'ar');
    expect(await screen.findByText('محمي برمز')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'مين يقرأ؟' })).toBeInTheDocument();
  });

  it('shows an error with retry when profiles fail to load', async () => {
    mockApi([{ method: 'GET', path: '/api/profiles', status: 500, body: problem('INTERNAL', 500) }]);
    mount('/profiles');
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('passes axe, picker and PIN dialog (%s)', async (language) => {
    mockApi(base as never);
    const { container } = mount(`/profiles?unlock=${owner.id}`, language, sessionLocked);
    await screen.findByRole('dialog');
    expect(await axeViolations(container)).toEqual([]);
    expect(await axeViolations(document.body)).toEqual([]);
  });

  it('says who is reading on this device now, and only that person', async () => {
    mockApi([...base]);
    mount('/profiles', 'en', sessionFor(member));
    const here = await screen.findByRole('button', { name: /Omar/ });
    expect(here).toHaveAttribute('aria-current', 'true');
    expect(here).toHaveTextContent('Here now');
    expect(screen.getByRole('button', { name: /سارة/ })).not.toHaveTextContent('Here now');
  });
});
