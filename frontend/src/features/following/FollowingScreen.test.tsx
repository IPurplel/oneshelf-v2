import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { api } from '../../api/client';
import type { FollowItem } from '../../api/types';
import { ToastProvider } from '../../app/toast';
import { type MockRoute, member, mockApi as rawMockApi, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import FollowingScreen from './FollowingScreen';

const sourcesRoute: MockRoute = {
  method: 'GET',
  path: '/api/sources',
  body: {
    items: [
      { id: 'mangadex', name: 'MangaDex' },
      { id: '3asq', name: 'العاشق' },
    ],
  },
};
const mockApi = (routes: MockRoute[]) => rawMockApi([sourcesRoute, ...routes]);
const hoursAgo = (h: number) => new Date(Date.now() - h * 3600_000).toISOString();
const item = (over: Partial<FollowItem>): FollowItem => ({
  track_id: 't-vg',
  work_id: 'w-vg',
  work_title: 'Vagabond',
  cover_id: null,
  source_id: 'mangadex',
  language: 'en',
  notify: true,
  download_new: false,
  download_allowed: false,
  created_at: '2026-12-01T09:00:00Z',
  new_units: 0,
  check_state: 'ok',
  last_check_at: hoursAgo(3),
  next_check_at: null,
  ...over,
});
const rows: FollowItem[] = [
  item({}),
  item({
    track_id: 't-ay',
    work_id: 'w-ay',
    work_title: 'الأيام',
    source_id: '3asq',
    language: 'ar',
    check_state: 'pending',
    last_check_at: null,
  }),
  item({ track_id: 't-sl', work_id: 'w-sl', work_title: 'Solo Leveling', check_state: 'suspicious' }),
  item({
    track_id: 't-op',
    work_id: 'w-op',
    work_title: 'ون بيس',
    check_state: 'error',
    notify: false,
    download_new: true,
    download_allowed: true,
  }),
];

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(
    <ToastProvider>
      <FollowingScreen />
    </ToastProvider>,
    {
      route: '/following',
      path: '/following',
      language,
      session: sessionFor(member),
      routes: [{ path: '/search', element: <p>search reached</p> }],
    },
  );
const list = (items: FollowItem[]) => ({ method: 'GET' as const, path: '/api/follows', body: { items } });
const rowOf = (title: string) => screen.getByRole('listitem', { name: title });
const openMenu = async (title: string) =>
  userEvent.click(within(rowOf(title)).getByRole('button', { name: new RegExp(`Options for.*${title}`) }));

describe('FollowingScreen', () => {
  it('renders a row per follow with its check state as one quiet line', async () => {
    mockApi([list(rows)]);
    mount();
    expect(await screen.findByText('Checked 3 hours ago')).toBeInTheDocument();
    expect(within(rowOf('الأيام')).getByText('Waiting for the first check')).toBeInTheDocument();
    expect(
      within(rowOf('Solo Leveling')).getByText('The chapter list looks incomplete. Checking again'),
    ).toBeInTheDocument();
    expect(within(rowOf('ون بيس')).getByText("Couldn't check")).toBeInTheDocument();
    expect(within(rowOf('Vagabond')).getByRole('link', { name: /Vagabond/ })).toHaveAttribute(
      'href',
      '/works/w-vg',
    );
    expect(await within(rowOf('Vagabond')).findByText(/MangaDex/)).toBeInTheDocument();
  });

  it('a follow whose source was removed from the app never shows the raw source id', async () => {
    mockApi([list([item({ source_id: 'gone-source' })])]);
    mount();
    expect(await screen.findByText(/Removed source/)).toBeInTheDocument();
    expect(screen.queryByText(/gone-source/)).toBeNull();
  });

  it('toggling notifications PUTs notify with download_new unchanged', async () => {
    const api = mockApi([
      list(rows),
      {
        method: 'PUT',
        path: '/api/follows/t-op',
        handler: ({ body }) => ({ body: { ...rows[3], ...(body as object) } }),
      },
    ]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('ون بيس');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Turn notifications on' }));
    const put = api.calls.find((c) => c.method === 'PUT');
    expect(put?.body).toEqual({ notify: true, download_new: true });
  });

  it('drops a download opt-in the household no longer allows (E62 would answer 422)', async () => {
    const stale = item({ download_new: true, download_allowed: false });
    const api = mockApi([list([stale]), { method: 'PUT', path: '/api/follows/t-vg', body: stale }]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Turn notifications off' }));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ notify: false, download_new: false });
  });

  it('turning notifications off sends notify false', async () => {
    const api = mockApi([list(rows), { method: 'PUT', path: '/api/follows/t-vg', body: rows[0] }]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Turn notifications off' }));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ notify: false, download_new: false });
  });

  it('unfollow then Undo calls DELETE then restore and the row returns', async () => {
    let removed = false;
    const api = mockApi([
      {
        method: 'GET',
        path: '/api/follows',
        handler: () => ({ body: { items: removed ? rows.slice(1) : rows } }),
      },
      {
        method: 'DELETE',
        path: '/api/follows/t-vg',
        handler: () => {
          removed = true;
          return { body: { track_id: 't-vg', undo_until: hoursAgo(-1) } };
        },
      },
      {
        method: 'POST',
        path: '/api/follows/t-vg/restore',
        handler: () => {
          removed = false;
          return { body: rows[0] };
        },
      },
    ]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Unfollow' }));
    await vi.waitFor(() =>
      expect(screen.queryByRole('listitem', { name: 'Vagabond' })).not.toBeInTheDocument(),
    );
    const goneRow = screen.getByRole('listitem', { name: 'No longer following Vagabond' });
    await userEvent.click(within(goneRow).getByRole('button', { name: 'Undo' }));
    expect(await screen.findByRole('listitem', { name: 'Vagabond' })).toBeInTheDocument();
    const order = api.calls.filter((c) => c.method !== 'GET').map((c) => `${c.method} ${c.path}`);
    expect(order).toEqual(['DELETE /api/follows/t-vg', 'POST /api/follows/t-vg/restore']);
  });

  it('unfollowed row stays with Undo until undo_until, then disappears', async () => {
    let removed = false;
    mockApi([
      {
        method: 'GET',
        path: '/api/follows',
        handler: () => ({ body: { items: removed ? rows.slice(1) : rows } }),
      },
    ]);
    // api.del discards the body today; hand the screen the E63 answer a body-returning client will give.
    vi.spyOn(api, 'del').mockImplementation(async () => {
      removed = true;
      return { track_id: 't-vg', undo_until: new Date(Date.now() + 600).toISOString() } as never;
    });
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Unfollow' }));
    const row = await screen.findByRole('listitem', { name: 'No longer following Vagabond' });
    expect(within(row).getByRole('button', { name: 'Undo' })).toBeInTheDocument();
    await vi.waitFor(() => expect(row).not.toBeInTheDocument(), { timeout: 2000 });
  });

  it('a failed undo says so on the row and keeps it', async () => {
    let removed = false;
    mockApi([
      {
        method: 'GET',
        path: '/api/follows',
        handler: () => ({ body: { items: removed ? rows.slice(1) : rows } }),
      },
      {
        method: 'DELETE',
        path: '/api/follows/t-vg',
        handler: () => {
          removed = true;
          return { status: 204 };
        },
      },
      {
        method: 'POST',
        path: '/api/follows/t-vg/restore',
        status: 500,
        body: { code: 'INTERNAL', status: 500 },
      },
    ]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Unfollow' }));
    const row = await screen.findByRole('listitem', { name: 'No longer following Vagabond' });
    await userEvent.click(within(row).getByRole('button', { name: 'Undo' }));
    expect(await within(row).findByRole('alert')).toBeInTheDocument();
    expect(row).toBeInTheDocument();
  });

  it('a failed notify toggle shows an inline error on that row', async () => {
    mockApi([
      list(rows),
      { method: 'PUT', path: '/api/follows/t-vg', status: 500, body: { code: 'INTERNAL', status: 500 } },
    ]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Turn notifications off' }));
    expect(await within(rowOf('Vagabond')).findByRole('alert')).toBeInTheDocument();
    expect(within(rowOf('الأيام')).queryByRole('alert')).not.toBeInTheDocument();
  });

  it('check now says "Checked recently" when throttled', async () => {
    const api = mockApi([
      list(rows),
      {
        method: 'POST',
        path: '/api/follows/t-vg/check',
        body: { track_id: 't-vg', queued: false, next_check_at: null },
      },
    ]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Check now' }));
    expect(await within(rowOf('Vagabond')).findByText('Checked recently')).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'POST' && c.path === '/api/follows/t-vg/check')).toBe(true);
  });

  it('check now confirms when queued', async () => {
    mockApi([
      list(rows),
      {
        method: 'POST',
        path: '/api/follows/t-vg/check',
        body: { track_id: 't-vg', queued: true, next_check_at: null },
      },
    ]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    await openMenu('Vagabond');
    await userEvent.click(screen.getByRole('menuitem', { name: 'Check now' }));
    expect(await screen.findByText('Check requested')).toBeInTheDocument();
  });

  it('empty state links to Search', async () => {
    mockApi([list([])]);
    mount();
    expect(await screen.findByText(/You are not following any work yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Search' }));
    expect(await screen.findByText('search reached')).toBeInTheDocument();
  });

  it('shows an error state with retry', async () => {
    mockApi([{ method: 'GET', path: '/api/follows', status: 500, body: { code: 'INTERNAL', status: 500 } }]);
    mount();
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('Arabic: Western digits and Arabic labels, no axe violations', async () => {
    mockApi([list(rows)]);
    const { container } = mount('ar');
    expect(await screen.findByText(/آخر فحص/)).toBeInTheDocument();
    expect(screen.getByText(/آخر فحص/).textContent).toMatch(/3/);
    expect(screen.getByRole('heading', { name: 'المتابَعة' })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('says once for the whole list that nothing has been checked yet', async () => {
    mockApi([list(rows.map((r) => ({ ...r, check_state: 'pending', last_check_at: null })))]);
    mount();
    expect(await screen.findByText('All are waiting for their first check')).toBeInTheDocument();
    expect(screen.queryByText('Waiting for the first check')).not.toBeInTheDocument();
  });

  it('says on each row what following does, in the words of the work page', async () => {
    mockApi([list(rows)]);
    mount();
    await screen.findByText('Checked 3 hours ago');
    expect(
      within(rowOf('Vagabond')).getByText('You are told when a new chapter is out.'),
    ).toBeInTheDocument();
    expect(
      within(rowOf('ون بيس')).getByText('New chapters are downloaded, without notifications.'),
    ).toBeInTheDocument();
  });

  it('keeps Updates one tap away', async () => {
    mockApi([list(rows)]);
    mount();
    expect(screen.getByRole('link', { name: 'Updates' })).toHaveAttribute('href', '/updates');
    expect(screen.getByRole('link', { name: 'Following' })).toHaveAttribute('aria-current', 'page');
  });
});
