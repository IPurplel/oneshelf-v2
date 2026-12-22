import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { HistoryEntry, HistoryPage, ReadingStats, StatsRange } from '../../api/types';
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
const stats = (range: StatsRange, extra: Partial<ReadingStats> = {}): ReadingStats => ({
  range,
  tz: 'UTC',
  active_seconds: 7500,
  sessions: 9,
  days_read: 4,
  units_completed: 6,
  works_read: 2,
  current_streak_days: 3,
  longest_streak_days: 5,
  top_works: [{ work: work('w1', 'Vagabond'), active_seconds: 5400 }],
  ...extra,
});
const page1: HistoryPage = {
  items: [
    entry('h1', 'w1', 'Vagabond', '2026-12-19T10:00:00Z', 1500),
    entry('h2', 'w2', 'Berserk', '2026-12-19T12:30:00Z', 600),
    entry('h3', 'w1', 'Vagabond', '2026-12-18T12:00:00Z', 900),
  ],
  next_before: 'cur1',
};
const page2: HistoryPage = {
  items: [entry('h4', 'w2', 'Berserk', '2026-12-10T12:00:00Z', 300)],
  next_before: null,
};

function routes(opts: { enabled?: boolean } = {}) {
  const state = { enabled: opts.enabled ?? true };
  return [
    {
      method: 'GET' as const,
      path: '/api/history/stats',
      handler: ({ url }: { url: URL }) => ({
        body: stats((url.searchParams.get('range') ?? '30d') as StatsRange, {
          active_seconds: url.searchParams.get('range') === '7d' ? 600 : 7500,
        }),
      }),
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

describe('HistoryScreen', () => {
  it('groups by local day', async () => {
    mockApi(routes());
    mount();
    const headings = await screen.findAllByRole('heading', { level: 3 });
    expect(headings).toHaveLength(2);
    const first = headings[0]?.nextElementSibling as HTMLElement;
    expect(within(first).getAllByRole('listitem')).toHaveLength(2);
    expect(within(first).getByText(/25 min/)).toBeInTheDocument();
    expect(within(first).getByText('Finished')).toBeInTheDocument();
  });

  it('sends the browser time zone as tz', async () => {
    const api = mockApi(routes());
    mount();
    await screen.findAllByRole('heading', { level: 3 });
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    expect(api.calls.find((c) => c.path === '/api/history/stats')?.url.searchParams.get('tz')).toBe(tz);
  });

  it('shows the figures as text', async () => {
    mockApi(routes());
    mount();
    expect(await screen.findByText('2 h 5 min')).toBeInTheDocument();
    expect(screen.getByText('3 days')).toBeInTheDocument();
    expect(screen.getByText('5 days')).toBeInTheDocument();
    expect(screen.getByText('Vagabond · 1 h 30 min')).toBeInTheDocument();
  });

  it('loads more with the cursor', async () => {
    const api = mockApi(routes());
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Load more' }));
    await screen.findAllByText(/Berserk/);
    expect(api.calls.some((c) => c.url.searchParams.get('before') === 'cur1')).toBe(true);
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument();
    expect(screen.getAllByRole('heading', { level: 3 })).toHaveLength(3);
  });

  it('stats range switches', async () => {
    const api = mockApi(routes());
    mount();
    await screen.findByText('2 h 5 min');
    await userEvent.click(screen.getByRole('radio', { name: '7 days' }));
    expect(await screen.findByText('10 min')).toBeInTheDocument();
    expect(
      api.calls.some((c) => c.path === '/api/history/stats' && c.url.searchParams.get('range') === '7d'),
    ).toBe(true);
  });

  it('clear history confirms and says what is kept', async () => {
    const api = mockApi(routes());
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Clear history' }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent(/progress, shelf, notes, bookmarks and collections stay/i);
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Clear history' }));
    await vi.waitFor(() =>
      expect(api.calls.some((c) => c.method === 'DELETE' && c.path === '/api/history')).toBe(true),
    );
  });

  it('row menu removes one entry or every entry of the work', async () => {
    const api = mockApi(routes());
    mount();
    await screen.findAllByRole('heading', { level: 3 });
    await userEvent.click(screen.getAllByRole('button', { name: 'Options for Vagabond' })[0] as HTMLElement);
    await userEvent.click(screen.getByRole('menuitem', { name: 'Remove this entry' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.path === '/api/history/h1')).toBe(true));
    await userEvent.click(screen.getAllByRole('button', { name: 'Options for Berserk' })[0] as HTMLElement);
    await userEvent.click(screen.getByRole('menuitem', { name: 'Remove all of this work' }));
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
    await screen.findAllByRole('heading', { level: 3 });
    await userEvent.click(screen.getAllByRole('button', { name: 'Options for Vagabond' })[0] as HTMLElement);
    await userEvent.click(screen.getByRole('menuitem', { name: 'Remove this entry' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('shows the error when pausing fails', async () => {
    mockApi([
      ...routes().filter((r) => r.method !== 'PUT'),
      { method: 'PUT', path: '/api/history/settings', status: 500, body: problem('INTERNAL', 500) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('switch', { name: 'Pause history' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('keeps the clear dialog open and shows the error when clearing fails', async () => {
    mockApi([
      ...routes().filter((r) => !(r.method === 'DELETE' && r.path === '/api/history')),
      { method: 'DELETE', path: '/api/history', status: 500, body: problem('INTERNAL', 500) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Clear history' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Clear history' }));
    expect(await within(dialog).findByRole('alert')).toBeInTheDocument();
  });

  it('aligns to the shelf-area container, not a centred narrow column', async () => {
    mockApi(routes());
    const { container } = mount();
    await screen.findAllByRole('heading', { level: 3 });
    expect((container.firstElementChild as HTMLElement).className).toContain('max-w-(--page-max)');
  });

  it('pause history toggles', async () => {
    const api = mockApi(routes());
    mount();
    const toggle = await screen.findByRole('switch', { name: 'Pause history' });
    expect(toggle).toHaveAttribute('aria-checked', 'false');
    await userEvent.click(toggle);
    await vi.waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ enabled: false }),
    );
    await vi.waitFor(() =>
      expect(screen.getByRole('switch', { name: 'Pause history' })).toHaveAttribute('aria-checked', 'true'),
    );
  });

  it('empty history says so', async () => {
    mockApi([
      ...routes().filter((r) => r.path !== '/api/history' || r.method !== 'GET'),
      { method: 'GET', path: '/api/history', body: { items: [], next_before: null } },
    ]);
    mount();
    expect(await screen.findByText(/Nothing read yet/)).toBeInTheDocument();
  });

  it.each(['en', 'ar'] as const)('axe green (%s)', async (language) => {
    mockApi(routes());
    const { container } = mount(language);
    await screen.findAllByRole('heading', { level: 3 });
    expect(await axeViolations(container)).toEqual([]);
  });
});
