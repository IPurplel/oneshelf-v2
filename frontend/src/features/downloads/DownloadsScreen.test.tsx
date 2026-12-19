import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { FileJob } from '../../api/types';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import DownloadsScreen from './DownloadsScreen';
import { job } from './jobFixtures';

type Lists = { active: FileJob[]; finished: FileJob[]; paused?: boolean };

function api(lists: Lists, extra: object[] = []) {
  return mockApi([
    {
      method: 'GET',
      path: '/api/files/jobs',
      handler: ({ url }) => ({
        body: {
          jobs: url.searchParams.get('scope') === 'active' ? lists.active : lists.finished,
          paused: lists.paused ?? false,
        },
      }),
    },
    { method: 'GET', path: '/api/sources', body: { items: sources } },
    ...(extra as never[]),
  ]);
}
const mount = (who = member, language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<DownloadsScreen />, {
    route: '/downloads',
    path: '/downloads',
    language,
    session: sessionFor(who),
  });

describe('DownloadsScreen', () => {
  it('shows the title and an empty sentence when there are no jobs', async () => {
    api({ active: [], finished: [] });
    mount();
    expect(await screen.findByRole('heading', { level: 1, name: 'Downloads' })).toBeInTheDocument();
    expect(await screen.findByText(/Nothing is being saved/)).toBeInTheDocument();
  });

  it('member sees own jobs with a cancel button that posts E48', async () => {
    const a = api({ active: [job({ state: 'queued' })], finished: [] }, [
      { method: 'POST', path: '/api/files/jobs/j-1/cancel', body: job({ state: 'cancelled' }) },
    ]);
    mount();
    const row = (await screen.findByText('الفصل 1')).closest('li') as HTMLElement;
    expect(within(row).getByText('Waiting')).toBeInTheDocument();
    expect(within(row).getByText('العاشق')).toBeInTheDocument();
    await userEvent.click(within(row).getByRole('button', { name: /^Cancel saving/ }));
    await vi.waitFor(() =>
      expect(a.calls.some((c) => c.method === 'POST' && c.path === '/api/files/jobs/j-1/cancel')).toBe(true),
    );
  });

  it('a running job shows a determinate progress line from pages', async () => {
    api({ active: [job({ state: 'running', pages_done: 5, pages_total: 20 })], finished: [] });
    mount();
    const bar = await screen.findByRole('progressbar');
    expect(bar).toHaveAttribute('aria-valuenow', '25');
  });

  it('a waiting job says why in one line', async () => {
    api({ active: [job({ state: 'waiting', wait_reason: 'space' })], finished: [] });
    mount();
    expect(
      await screen.findByText('Not enough free space. Free some space to continue.'),
    ).toBeInTheDocument();
  });

  it('owner sees the requester of other profiles jobs', async () => {
    api({
      active: [{ ...job({ mine: false }), requester_name: 'Omar' } as FileJob],
      finished: [],
    });
    mount(owner, 'en');
    expect(await screen.findByText(/Omar/)).toBeInTheDocument();
  });

  it('retry on a failed job posts E49 and shows the translated error', async () => {
    const a = api(
      { active: [], finished: [job({ id: 'j-9', state: 'failed', error_code: 'STORAGE_FULL' })] },
      [{ method: 'POST', path: '/api/files/jobs/j-9/retry', body: job({ id: 'j-9', state: 'queued' }) }],
    );
    mount();
    const row = (await screen.findByText('الفصل 1')).closest('li') as HTMLElement;
    expect(within(row).getByText('Failed')).toBeInTheDocument();
    expect(within(row).getByText(/storage is full/i)).toBeInTheDocument();
    await userEvent.click(within(row).getByRole('button', { name: /^Retry saving/ }));
    await vi.waitFor(() =>
      expect(a.calls.some((c) => c.path === '/api/files/jobs/j-9/retry' && c.method === 'POST')).toBe(true),
    );
  });

  it('a paused queue shows one line and the owner can resume it (E55)', async () => {
    const settings = {
      backup_enabled: false,
      backup_time: '03:00',
      keep_daily: 7,
      keep_weekly: 4,
      downloads_paused: true,
      content_min_free_gib: 5,
      source_downloads: {},
    };
    const a = api({ active: [job()], finished: [], paused: true }, [
      { method: 'GET', path: '/api/settings/files', body: settings },
      { method: 'PUT', path: '/api/settings/files', body: { ...settings, downloads_paused: false } },
    ]);
    mount(owner, 'en');
    expect(await screen.findByText('Downloads are paused by the owner.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Resume' }));
    await vi.waitFor(() => {
      const put = a.calls.find((c) => c.method === 'PUT' && c.path === '/api/settings/files');
      expect(put?.body).toMatchObject({ downloads_paused: false, backup_time: '03:00' });
    });
  });

  it('a member sees the paused line without a resume button', async () => {
    api({ active: [job()], finished: [], paused: true });
    mount(member);
    expect(await screen.findByText('Downloads are paused by the owner.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Resume' })).not.toBeInTheDocument();
  });

  it('shows a load error with retry', async () => {
    mockApi([
      { method: 'GET', path: '/api/files/jobs', status: 500, body: problem('INTERNAL', 500) },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
    ]);
    mount();
    expect(await screen.findAllByRole('alert')).not.toHaveLength(0);
  });

  it('polls every 2 s while a job is active and stops when nothing is', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const lists: Lists = { active: [job({ state: 'running' })], finished: [] };
      const a = api(lists);
      mount();
      await screen.findByText('الفصل 1');
      const activeCalls = () => a.calls.filter((c) => c.url.searchParams.get('scope') === 'active').length;
      const before = activeCalls();
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      await vi.waitFor(() => expect(activeCalls()).toBeGreaterThan(before));
      lists.active = [];
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      await vi.waitFor(() => expect(screen.queryByText('Active')).not.toBeInTheDocument());
      const settled = activeCalls();
      await act(async () => {
        vi.advanceTimersByTime(10000);
      });
      expect(activeCalls()).toBe(settled);
    } finally {
      vi.useRealTimers();
    }
  });

  it('renders in Arabic with Arabic section names and no axe violations', async () => {
    api({
      active: [job({ state: 'running', pages_done: 3, pages_total: 12 })],
      finished: [job({ id: 'j-2', state: 'done', unit_label: 'الفصل 2' })],
    });
    const view = mount(owner, 'ar');
    expect(await screen.findByRole('heading', { level: 1, name: 'التنزيلات' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'جارٍ' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'انتهى' })).toBeInTheDocument();
    expect(await axeViolations(view.container)).toEqual([]);
  });
});
