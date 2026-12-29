import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useParams } from 'react-router';
import type { FollowItem, TrackFollow, UnitList } from '../../api/types';
import { ToastProvider } from '../../app/toast';
import { mockApi, problem, renderWithProviders } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { FollowPanel, NewChapters } from './FollowPanel';

const item = (over: Partial<FollowItem> = {}): FollowItem => ({
  track_id: 't1',
  work_id: 'w1',
  work_title: 'One Piece',
  cover_id: null,
  source_id: 'mangadex',
  language: 'en',
  notify: true,
  download_new: false,
  download_allowed: false,
  created_at: '2026-12-01T00:00:00Z',
  new_units: 0,
  check_state: 'ok',
  last_check_at: null,
  next_check_at: null,
  ...over,
});
const track = (over: Partial<TrackFollow> = {}): TrackFollow => ({
  track_id: 't1',
  source_id: 'mangadex',
  language: 'en',
  followable: true,
  following: null,
  new_unit_ids: [],
  ...over,
});
const sourcesRoute = { method: 'GET' as const, path: '/api/sources', body: { items: sources } };
const follows = (tracks: TrackFollow[]) => ({
  method: 'GET' as const,
  path: '/api/works/w1/follows',
  body: { work_id: 'w1', tracks },
});
const summary = (unread: number) => ({
  method: 'GET' as const,
  path: '/api/follows/summary',
  body: { unread, works: unread ? [{ work_id: 'w1', new_units: unread }] : [] },
});
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(
    <ToastProvider>
      <FollowPanel workId="w1" />
      <NewChapters workId="w1" />
    </ToastProvider>,
    { language },
  );

/** The panel under a `/works/:id` route: navigating between works keeps the same component mounted. */
function ByRoute() {
  const { id = '' } = useParams();
  return <FollowPanel workId={id} />;
}

describe('FollowPanel', () => {
  it('follow PUTs notify true and download_new false', async () => {
    const put = { method: 'PUT' as const, path: '/api/follows/t1', body: item() };
    const { calls, restore } = mockApi([sourcesRoute, follows([track()]), put]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /^Follow/ }));
      await waitFor(() =>
        expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ notify: true, download_new: false }),
      );
    } finally {
      restore();
    }
  });

  it('hides the download switch when download_allowed is false', async () => {
    const { restore } = mockApi([sourcesRoute, follows([track({ following: item() })])]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      expect(screen.getByRole('menuitemcheckbox', { name: /notifications/i })).toBeInTheDocument();
      expect(screen.queryByRole('menuitemcheckbox', { name: /Download new/ })).toBeNull();
    } finally {
      restore();
    }
  });

  it.each([
    [{ notify: true }, 'Following', 'You are told when a new chapter is out.'],
    [
      { notify: true, download_new: true, download_allowed: true },
      'Following',
      'You are told, and new chapters are downloaded.',
    ],
    [{ notify: false }, 'Following, muted', 'You follow it without notifications.'],
    [
      { notify: false, download_new: true, download_allowed: true },
      'Following, muted',
      'New chapters are downloaded, without notifications.',
    ],
  ])('says what following does now: %o', async (over, word, line) => {
    const { restore } = mockApi([sourcesRoute, follows([track({ following: item(over) })])]);
    try {
      mount();
      const button = await screen.findByRole('button', { name: /Following/ });
      expect(button).toHaveTextContent(new RegExp(`^${word}$`));
      await userEvent.click(button);
      expect(screen.getByRole('menu')).toHaveAccessibleDescription(line);
    } finally {
      restore();
    }
  });

  it('drops a download opt-in the household no longer allows when notifications change', async () => {
    const stale = item({ download_new: true, download_allowed: false });
    const put = { method: 'PUT' as const, path: '/api/follows/t1', body: stale };
    const { calls, restore } = mockApi([sourcesRoute, follows([track({ following: stale })]), put]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      await userEvent.click(screen.getByRole('menuitemcheckbox', { name: /notifications/i }));
      await waitFor(() =>
        expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ notify: false, download_new: false }),
      );
    } finally {
      restore();
    }
  });

  it('shows the download switch when allowed and PUTs the explicit opt-in', async () => {
    const put = { method: 'PUT' as const, path: '/api/follows/t1', body: item() };
    const { calls, restore } = mockApi([
      sourcesRoute,
      follows([track({ following: item({ download_allowed: true }) })]),
      put,
    ]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      await userEvent.click(screen.getByRole('menuitemcheckbox', { name: /Download new/ }));
      await waitFor(() =>
        expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({ notify: true, download_new: true }),
      );
    } finally {
      restore();
    }
  });

  it('unfollow shows a toast with Undo that restores the follow', async () => {
    const { calls, restore } = mockApi([
      sourcesRoute,
      follows([track({ following: item() })]),
      {
        method: 'DELETE',
        path: '/api/follows/t1',
        body: { track_id: 't1', undo_until: '2026-12-20T00:00:30Z' },
      },
      { method: 'POST', path: '/api/follows/t1/restore', body: item() },
    ]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      await userEvent.click(screen.getByRole('menuitem', { name: /Unfollow/ }));
      await waitFor(() => expect(calls.some((c) => c.method === 'DELETE')).toBe(true));
      await userEvent.click(await screen.findByRole('button', { name: 'Undo' }));
      await waitFor(() => expect(calls.some((c) => c.path === '/api/follows/t1/restore')).toBe(true));
    } finally {
      restore();
    }
  });

  it('with several editions, unfollowing closes the sheet so that Undo can be reached', async () => {
    const { calls, restore } = mockApi([
      sourcesRoute,
      follows([track({ following: item() }), track({ track_id: 't2', language: 'ar' })]),
      {
        method: 'DELETE',
        path: '/api/follows/t1',
        body: { track_id: 't1', undo_until: '2026-12-20T00:00:30Z' },
      },
      { method: 'POST', path: '/api/follows/t1/restore', body: item() },
    ]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      const sheet = await screen.findByRole('dialog');
      await userEvent.click(within(sheet).getByRole('button', { name: /Following/ }));
      await userEvent.click(within(sheet).getByRole('menuitem', { name: /Unfollow/ }));
      const undo = await screen.findByRole('button', { name: 'Undo' });
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      await userEvent.click(undo);
      await waitFor(() => expect(calls.some((c) => c.path === '/api/follows/t1/restore')).toBe(true));
    } finally {
      restore();
    }
  });

  it('renders nothing when no track is followable', async () => {
    const { calls, restore } = mockApi([sourcesRoute, follows([track({ followable: false })])]);
    try {
      const { container } = mount();
      await waitFor(() => expect(calls.some((c) => c.path === '/api/works/w1/follows')).toBe(true));
      await new Promise((r) => setTimeout(r, 20));
      expect(container.querySelector('section')).toBeNull();
      expect(screen.queryByRole('button')).toBeNull();
    } finally {
      restore();
    }
  });

  it('marks the work read once on mount, only when it has unread notifications', async () => {
    const read = {
      method: 'POST' as const,
      path: '/api/notifications/read',
      body: { updated: 1, unread: 0 },
    };
    const { calls, restore } = mockApi([
      sourcesRoute,
      follows([track({ following: item(), new_unit_ids: ['u1', 'u2'] })]),
      summary(2),
      read,
      {
        method: 'GET',
        path: '/api/tracks/t1/units',
        body: {
          track_id: 't1',
          units: [],
          catalog: { fetched_at: null, complete: true, unit_count: 0, refreshing: false },
          refresh_error: null,
        } satisfies UnitList,
      },
    ]);
    try {
      mount();
      await screen.findByText('2 new chapters');
      await waitFor(() => expect(calls.filter((c) => c.path === '/api/notifications/read')).toHaveLength(1));
      expect(calls.find((c) => c.path === '/api/notifications/read')?.body).toEqual({ work_id: 'w1' });
    } finally {
      restore();
    }
  });

  it('marks the next work read too when the panel stays mounted across a work-to-work navigation', async () => {
    const tracksOf = (w: string) => ({
      method: 'GET' as const,
      path: `/api/works/${w}/follows`,
      body: { work_id: w, tracks: [track({ track_id: `t-${w}`, following: item({ track_id: `t-${w}` }) })] },
    });
    const { calls, restore } = mockApi([
      sourcesRoute,
      tracksOf('w1'),
      tracksOf('w2'),
      {
        method: 'GET',
        path: '/api/follows/summary',
        body: {
          unread: 2,
          works: [
            { work_id: 'w1', new_units: 1 },
            { work_id: 'w2', new_units: 1 },
          ],
        },
      },
      { method: 'POST', path: '/api/notifications/read', body: { unread: 1 } },
    ]);
    try {
      const { router } = renderWithProviders(
        <ToastProvider>
          <ByRoute />
        </ToastProvider>,
        { route: '/works/w1', path: '/works/:id' },
      );
      const reads = () => calls.filter((c) => c.path === '/api/notifications/read').map((c) => c.body);
      await waitFor(() => expect(reads()).toEqual([{ work_id: 'w1' }]));
      await act(() => router.navigate('/works/w2'));
      await waitFor(() => expect(reads()).toEqual([{ work_id: 'w1' }, { work_id: 'w2' }]));
    } finally {
      restore();
    }
  });

  it('does not call E66 when there is nothing unread', async () => {
    const { calls, restore } = mockApi([sourcesRoute, follows([track({ following: item() })]), summary(0)]);
    try {
      mount();
      await screen.findByRole('button', { name: /Following/ });
      await new Promise((r) => setTimeout(r, 20));
      expect(calls.some((c) => c.path === '/api/notifications/read')).toBe(false);
    } finally {
      restore();
    }
  });

  it('links new chapters to the reader', async () => {
    const { restore } = mockApi([
      sourcesRoute,
      follows([track({ following: item(), new_unit_ids: ['u1'] })]),
      summary(1),
      { method: 'POST', path: '/api/notifications/read', body: { updated: 1, unread: 0 } },
      {
        method: 'GET',
        path: '/api/tracks/t1/units',
        body: {
          track_id: 't1',
          units: [
            {
              id: 'u1',
              track_id: 't1',
              title: null,
              number: '12',
              volume: null,
              unit_type: 'chapter',
              order: 12,
              published_at: null,
              availability: 'available',
              external_url: null,
              groups: [],
              missing: false,
            },
          ],
          catalog: { fetched_at: null, complete: true, unit_count: 1, refreshing: false },
          refresh_error: null,
        },
      },
    ]);
    try {
      mount();
      const link = await screen.findByRole('link', { name: /12/ });
      expect(link).toHaveAttribute('href', '/read/u1');
    } finally {
      restore();
    }
  });

  it('a failed undo says so inline', async () => {
    const { calls, restore } = mockApi([
      sourcesRoute,
      follows([track({ following: item() })]),
      {
        method: 'DELETE',
        path: '/api/follows/t1',
        body: { track_id: 't1', undo_until: '2026-12-20T00:00:30Z' },
      },
      { method: 'POST', path: '/api/follows/t1/restore', status: 404, body: problem('NOT_FOUND', 404) },
    ]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      await userEvent.click(screen.getByRole('menuitem', { name: /Unfollow/ }));
      await userEvent.click(await screen.findByRole('button', { name: 'Undo' }));
      await waitFor(() => expect(calls.some((c) => c.path === '/api/follows/t1/restore')).toBe(true));
      expect(await screen.findByRole('alert')).toHaveTextContent(/find|found/i);
    } finally {
      restore();
    }
  });

  it('a failed notification toggle shows an inline error', async () => {
    const { restore } = mockApi([
      sourcesRoute,
      follows([track({ following: item() })]),
      { method: 'PUT', path: '/api/follows/t1', status: 404, body: problem('NOT_FOUND', 404) },
    ]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      await userEvent.click(screen.getByRole('menuitemcheckbox', { name: /notifications/i }));
      expect(await screen.findByRole('alert')).toBeInTheDocument();
    } finally {
      restore();
    }
  });

  it('the menu is a real menu: arrows move between items and Tab closes it', async () => {
    const { restore } = mockApi([sourcesRoute, follows([track({ following: item() })])]);
    try {
      mount();
      await userEvent.click(await screen.findByRole('button', { name: /Following/ }));
      expect(screen.getByRole('menuitemcheckbox', { name: /notifications/i })).toHaveFocus();
      await userEvent.keyboard('{ArrowDown}');
      expect(screen.getByRole('menuitem', { name: /Unfollow/ })).toHaveFocus();
      await userEvent.tab();
      expect(screen.queryByRole('menu')).toBeNull();
    } finally {
      restore();
    }
  });

  it('uses Arabic labels and passes axe', async () => {
    const { restore } = mockApi([sourcesRoute, follows([track()])]);
    try {
      const { container } = mount('ar');
      expect(await screen.findByRole('button', { name: /متابعة/ })).toBeInTheDocument();
      expect(await axeViolations(container)).toEqual([]);
    } finally {
      restore();
    }
  });

  it('Arabic following label', async () => {
    const { restore } = mockApi([sourcesRoute, follows([track({ following: item() })])]);
    try {
      mount('ar');
      const btn = await screen.findByRole('button', { name: /تتابعه/ });
      await userEvent.click(btn);
      expect(
        within(screen.getByRole('menu')).getByRole('menuitem', { name: /إلغاء المتابعة/ }),
      ).toBeInTheDocument();
    } finally {
      restore();
    }
  });
});
