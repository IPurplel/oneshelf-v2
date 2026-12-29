import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { HistoryEntry, HistoryPage, ReadingStats } from '../../api/types';
import { member, mockApi, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import HistoryScreen from './HistoryScreen';

const work = (id: string, title: string) => ({
  id,
  title,
  content_type: 'manga' as const,
  creator: null,
  cover_id: null,
});
const entry = (id: string, workId: string, title: string, start: string, seconds: number): HistoryEntry => ({
  id,
  work: work(workId, title),
  unit: { id: `u-${id}`, track_id: 't1', title: null, number: '12' },
  started_at: start,
  ended_at: new Date(new Date(start).getTime() + seconds * 1000).toISOString(),
  active_seconds: seconds,
  completed: id === 'h1',
});
const stats = (activeSeconds: number): ReadingStats => ({
  range: 'all',
  tz: 'UTC',
  active_seconds: activeSeconds,
  sessions: 9,
  days_read: 4,
  units_completed: 6,
  works_read: 2,
  current_streak_days: 3,
  longest_streak_days: 5,
  top_works: [{ work: work('w1', 'Vagabond'), active_seconds: 5400 }],
});
const page1: HistoryPage = {
  items: [
    entry('h1', 'w1', 'Vagabond', '2026-12-19T10:00:00Z', 1500),
    entry('h2', 'w2', 'Berserk', '2026-12-19T09:30:00Z', 600),
    {
      ...entry('h5', 'w1', 'Vagabond', '2026-12-19T09:00:00Z', 1200),
      unit: { id: 'u-h5', track_id: 't1', title: null, number: '11' },
    },
    entry('h3', 'w1', 'Vagabond', '2026-12-18T12:00:00Z', 900),
  ],
  next_before: 'cur1',
};
const page2: HistoryPage = {
  items: [entry('h4', 'w2', 'Berserk', '2026-12-10T12:00:00Z', 300)],
  next_before: null,
};

function routes(opts: { enabled?: boolean; seconds?: number } = {}) {
  const state = { enabled: opts.enabled ?? true };
  return [
    {
      method: 'GET' as const,
      path: '/api/history/stats',
      body: stats(opts.seconds ?? 7500),
    },
    {
      method: 'GET' as const,
      path: '/api/history',
      handler: ({ url }: { url: URL }) => ({
        body: url.searchParams.get('before') === 'cur1' ? page2 : page1,
      }),
    },
    {
      method: 'GET' as const,
      path: '/api/history/settings',
      handler: () => ({ body: { enabled: state.enabled } }),
    },
    {
      method: 'PUT' as const,
      path: '/api/history/settings',
      handler: ({ body }: { body: unknown }) => {
        state.enabled = (body as { enabled: boolean }).enabled;
        return { body };
      },
    },
    { method: 'DELETE' as const, path: '/api/history', status: 204 },
    { method: 'DELETE' as const, path: /^\/api\/history\/h\d/, status: 204 },
  ];
}

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<HistoryScreen />, {
    route: '/shelf/history',
    path: '/shelf/history',
    language,
    session: sessionFor(member),
  });

/** Every h2 but "Time read" is a day. */
const dayHeadings = async () => {
  await screen.findAllByRole('listitem');
  return screen.getAllByRole('heading', { level: 2 }).filter((h) => h.id.startsWith('day-'));
};
const choose = async (menu: string, item: string) => {
  await userEvent.click((await screen.findAllByRole('button', { name: menu }))[0] as HTMLElement);
  await userEvent.click(await screen.findByRole('menuitem', { name: item }));
};

describe('HistoryScreen', () => {
  it('groups by local day, one row per work with its chapters and time together', async () => {
    mockApi(routes());
    mount();
    const headings = await dayHeadings();
    expect(headings).toHaveLength(2);
    const rows = within(headings[0]?.nextElementSibling as HTMLElement).getAllByRole('listitem');
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent(/2 chapters, last: .*12/);
    expect(rows[0]).toHaveTextContent('45 min');
    expect(rows[1]).toHaveTextContent('10 min');
  });

  it('sends the browser time zone as tz', async () => {
    const api = mockApi(routes());
    mount();
    await dayHeadings();
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    expect(api.calls.find((c) => c.path === '/api/history/stats')?.url.searchParams.get('tz')).toBe(tz);
  });

  it.each([
    ['en', 20, 'Under 1 minute'],
    ['en', 7500, '2 hours 5 minutes'],
    ['en', 86400 + 3600, '1 day 1 hour'],
    ['ar', 2 * 86400 + 5 * 3600 + 12 * 60, 'يومان و5 ساعات و12 دقيقة'],
    ['ar', 86400, 'يوم واحد'],
  ] as const)('time read counts 24 hours of reading as a day (%s, %d s)', async (language, seconds, text) => {
    mockApi(routes({ seconds }));
    mount(language);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it('says the same time in minutes and leaves the other figures out', async () => {
    const api = mockApi(routes({ seconds: 191520 }));
    mount();
    expect(await screen.findByText(/3,192 minutes in all/)).toBeInTheDocument();
    expect(api.calls.find((c) => c.path === '/api/history/stats')?.url.searchParams.get('range')).toBe('all');
    expect(screen.queryByText(/streak|finished|most read|days read/i)).not.toBeInTheDocument();
  });

  it('says what a day is only under a figure that has days in it', async () => {
    mockApi(routes({ seconds: 7500 }));
    mount();
    expect(await screen.findByText('2 hours 5 minutes')).toBeInTheDocument();
    expect(screen.queryByText(/Every 24 hours/)).not.toBeInTheDocument();
  });

  it.each([true, false])('with nothing listed there is no figure (recording: %s)', async (enabled) => {
    mockApi([
      ...routes({ enabled, seconds: 0 }).filter((r) => r.path !== '/api/history' || r.method !== 'GET'),
      { method: 'GET', path: '/api/history', body: { items: [], next_before: null } },
    ]);
    mount();
    // paused: the banner says why, and nothing promises that a chapter would appear
    expect(await screen.findByText(enabled ? /Nothing read yet/ : /History is paused/)).toBeInTheDocument();
    await vi.waitFor(() =>
      expect(screen.queryByRole('heading', { name: 'Time read' })).not.toBeInTheDocument(),
    );
    if (!enabled) expect(screen.queryByText(/Nothing read yet/)).not.toBeInTheDocument();
  });

  it('loads more with the cursor', async () => {
    const api = mockApi(routes());
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Load more' }));
    await screen.findAllByText(/Berserk/);
    expect(api.calls.some((c) => c.url.searchParams.get('before') === 'cur1')).toBe(true);
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument();
    expect(await dayHeadings()).toHaveLength(3);
  });

  it('clear history confirms and says what is kept', async () => {
    const api = mockApi(routes());
    mount();
    await choose('History options', 'Clear history');
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent(/progress, shelf, notes, bookmarks and collections stay/i);
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Clear history' }));
    await vi.waitFor(() =>
      expect(api.calls.some((c) => c.method === 'DELETE' && c.path === '/api/history')).toBe(true),
    );
  });

  it('row menu removes the work from that day or every entry of the work', async () => {
    const api = mockApi(routes());
    mount();
    await dayHeadings();
    await choose('Options for Vagabond', "Remove this day's entry");
    await vi.waitFor(() => expect(api.calls.some((c) => c.path === '/api/history/h5')).toBe(true));
    expect(api.calls.some((c) => c.path === '/api/history/h1')).toBe(true);
    expect(api.calls.some((c) => c.path === '/api/history/h2')).toBe(false);
    await choose('Options for Berserk', 'Remove all of this work');
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent(/Berserk/);
    expect(api.calls.some((c) => c.method === 'DELETE' && c.url.searchParams.has('work_id'))).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove all' }));
    await vi.waitFor(() =>
      expect(
        api.calls.some(
          (c) =>
            c.method === 'DELETE' && c.path === '/api/history' && c.url.searchParams.get('work_id') === 'w2',
        ),
      ).toBe(true),
    );
  });

  it('shows the error when removing an entry fails', async () => {
    mockApi([
      ...routes().filter((r) => !String(r.path).includes('h\\d')),
      {
        method: 'DELETE',
        path: /^\/api\/history\/h\d/,
        status: 500,
        body: problem('INTERNAL', 500),
      },
    ]);
    mount();
    await dayHeadings();
    await choose('Options for Vagabond', "Remove this day's entry");
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('shows the error when pausing fails', async () => {
    mockApi([
      ...routes().filter((r) => r.method !== 'PUT'),
      { method: 'PUT', path: '/api/history/settings', status: 500, body: problem('INTERNAL', 500) },
    ]);
    mount();
    await choose('History options', 'Pause history');
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('keeps the clear dialog open and shows the error when clearing fails', async () => {
    mockApi([
      ...routes().filter((r) => !(r.method === 'DELETE' && r.path === '/api/history')),
      { method: 'DELETE', path: '/api/history', status: 500, body: problem('INTERNAL', 500) },
    ]);
    mount();
    await choose('History options', 'Clear history');
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Clear history' }));
    expect(await within(dialog).findByRole('alert')).toBeInTheDocument();
  });

  it('aligns to the shelf-area container, not a centred narrow column', async () => {
    mockApi(routes());
    const { container } = mount();
    await dayHeadings();
    expect((container.firstElementChild as HTMLElement).className).toContain('max-w-(--page-max)');
  });

  it('pause history toggles, and says so while paused', async () => {
    const api = mockApi(routes());
    mount();
    await dayHeadings();
    expect(screen.queryByText(/History is paused/)).not.toBeInTheDocument();
    await choose('History options', 'Pause history');
    expect(await screen.findByText(/History is paused/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Resume history' }));
    await vi.waitFor(() => expect(screen.queryByText(/History is paused/)).not.toBeInTheDocument());
    expect(api.calls.filter((c) => c.method === 'PUT').map((c) => c.body)).toEqual([
      { enabled: false },
      { enabled: true },
    ]);
  });

  it('empty history says so', async () => {
    mockApi([
      ...routes().filter((r) => r.path !== '/api/history' || r.method !== 'GET'),
      { method: 'GET', path: '/api/history', body: { items: [], next_before: null } },
    ]);
    mount();
    expect(await screen.findByText(/Nothing read yet/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open my shelf' })).toBeInTheDocument();
  });

  it.each(['en', 'ar'] as const)('axe green (%s)', async (language) => {
    mockApi(routes());
    const { container } = mount(language);
    await dayHeadings();
    expect(await axeViolations(container)).toEqual([]);
  });
});
