import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { FileJob } from '../../api/types';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import DownloadsScreen from './DownloadsScreen';
import { job } from './jobFixtures';

type Lists = { active: FileJob[]; finished: FileJob[]; paused?: boolean; finishedPaused?: boolean };

function api(lists: Lists, extra: object[] = []) {
  return mockApi([
    {
      method: 'GET',
      path: '/api/files/jobs',
      handler: ({ url }) => ({
        body: {
          jobs: url.searchParams.get('scope') === 'active' ? lists.active : lists.finished,
          paused:
            url.searchParams.get('scope') === 'active'
              ? (lists.paused ?? false)
              : (lists.finishedPaused ?? false),
        },
      }),
    },
    { method: 'GET', path: '/api/sources', body: { items: sources } },
    // covers are borrowed from the shelf
    { method: 'GET', path: '/api/shelf', body: { items: [] } },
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

  it('lists what runs now first, then what waits its turn, then what waits for something else', async () => {
    api({
      active: [
        job({ id: 'a', state: 'waiting', wait_reason: 'space', unit_label: 'first' }),
        job({ id: 'b', state: 'queued', unit_label: 'second' }),
        job({ id: 'c', state: 'running', unit_label: 'third' }),
      ],
      finished: [],
    });
    mount();
    await screen.findByText('third');
    const rows = screen.getAllByRole('listitem').map((row) => row.getAttribute('data-job-id'));
    expect(rows).toEqual(['c', 'b', 'a']);
  });

  it('shows chapter, volume and source as separate facts and keeps one spoken name for the row', async () => {
    api({ active: [job({ unit_number: '12', unit_volume: '2' })], finished: [] });
    mount();
    const row = (await screen.findByText('Chapter 12')).closest('li') as HTMLElement;
    expect(within(row).getByText('Vol. 2')).toBeInTheDocument();
    expect(within(row).getByText('العاشق')).toBeInTheDocument();
    expect(row).not.toHaveTextContent('·');
    expect(within(row).getByRole('button', { name: /Chapter 12 · Vol\. 2/ })).toBeInTheDocument();
  });

  it('shows the newest 20 finished and the rest on request, with focus on the first row that came', async () => {
    const finished = Array.from({ length: 25 }, (_, i) => job({ id: `f${i}`, state: 'done' }));
    api({ active: [], finished });
    mount();
    const more = await screen.findByRole('button', { name: 'Show all (25)' });
    expect(screen.getAllByRole('listitem')).toHaveLength(20);
    await userEvent.click(more);
    const rows = screen.getAllByRole('listitem');
    expect(rows).toHaveLength(25);
    expect(rows[20]).toHaveFocus();
    expect(more).not.toBeInTheDocument();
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
      active: [job({ mine: false, requested_by_name: 'Omar' })],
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
    expect(await screen.findByText('Downloads are paused.')).toBeInTheDocument();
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

describe('DownloadsScreen fixes (phase 3 review F1)', () => {
  it('a job that leaves the active list appears under Finished', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const lists: Lists = { active: [job({ state: 'running' })], finished: [] };
      api(lists);
      mount();
      await screen.findByText('الفصل 1');
      lists.active = [];
      lists.finished = [job({ state: 'done' })];
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      const heading = await screen.findByRole('heading', { name: 'Finished' });
      const section = heading.closest('section') as HTMLElement;
      expect(await within(section).findByText('Saved')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('the paused banner follows the active list only', async () => {
    api({
      active: [job()],
      finished: [job({ id: 'j-2', state: 'done' })],
      paused: false,
      finishedPaused: true,
    });
    mount();
    await screen.findByText('Waiting');
    expect(screen.queryByText(/paused by the owner/)).not.toBeInTheDocument();
  });

  it('a failed import has no Retry', async () => {
    api({
      active: [],
      finished: [job({ id: 'j-i', kind: 'import', state: 'failed', error_code: 'IMPORT_INVALID' })],
    });
    mount(owner);
    await screen.findByText('Failed');
    expect(screen.queryByRole('button', { name: /Retry/ })).not.toBeInTheDocument();
  });

  it('a job failed with INTERNAL shows no braces', async () => {
    api({ active: [], finished: [job({ state: 'failed', error_code: 'INTERNAL' })] });
    const view = mount();
    await screen.findByText('Failed');
    expect(view.container.textContent).not.toMatch(/[{}]/);
  });

  it('ROBOTS_DISALLOWED and UNAVAILABLE name the source', async () => {
    api({
      active: [],
      finished: [
        job({ id: 'a', state: 'failed', error_code: 'ROBOTS_DISALLOWED', unit_number: '1' }),
        job({ id: 'b', state: 'failed', error_code: 'UNAVAILABLE', unit_number: '2' }),
      ],
    });
    mount(member, 'ar');
    const rows = await screen.findAllByRole('listitem');
    expect(rows[0]?.textContent).toContain('العاشق');
    expect(rows[1]?.textContent).toContain('العاشق');
    expect(rows[0]?.textContent).not.toMatch(/[{}]/);
  });

  it('a job with unit_number 12 reads الفصل 12 in Arabic and Ch. 12 in English', async () => {
    api({ active: [job({ unit_label: '#12', unit_number: '12' })], finished: [] });
    const ar = mount(member, 'ar');
    expect(await screen.findByText('الفصل 12')).toBeInTheDocument();
    ar.unmount();
    mount(member, 'en');
    expect(await screen.findByText('Chapter 12')).toBeInTheDocument();
  });

  it('a unit title wins and a volume is added; no number or title falls back to unit_label', async () => {
    api({
      active: [
        job({ id: 'a', unit_number: '3', unit_volume: '2', unit_title: 'The Siege' }),
        job({ id: 'b', unit_label: 'Fallback label' }),
      ],
      finished: [],
    });
    mount();
    expect(await screen.findByText(/The Siege/)).toBeInTheDocument();
    expect(screen.getByText(/Vol\. 2/)).toBeInTheDocument();
    expect(screen.getByText('Fallback label')).toBeInTheDocument();
  });

  it('an imported file shows its name isolated with dir=auto', async () => {
    api({
      active: [],
      finished: [job({ kind: 'import', state: 'done', work_title: 'هجوم العمالقة 3', source_id: 'local' })],
    });
    mount(owner);
    // the clamped title element carries the direction itself; an element with dir is isolated too
    const link = await screen.findByRole('link', { name: 'هجوم العمالقة 3' });
    const name = within(link).getByText('هجوم العمالقة 3');
    expect(name).toHaveAttribute('dir', 'auto');
  });

  it('the local source reads ملفاتي only in Arabic', async () => {
    api({ active: [], finished: [job({ state: 'done', source_id: 'local' })] });
    mount(member, 'ar');
    expect(await screen.findByText('ملفاتي')).toBeInTheDocument();
    expect(screen.queryByText(/My files/)).not.toBeInTheDocument();
  });

  it('pages use the plural of the total in Arabic', async () => {
    api({ active: [job({ state: 'running', pages_done: 3, pages_total: 6 })], finished: [] });
    mount(member, 'ar');
    expect(await screen.findByText('3 من 6 صفحات')).toBeInTheDocument();
  });

  it('after Cancel, focus moves into the moved row', async () => {
    const lists: Lists = { active: [job({ state: 'queued' })], finished: [] };
    api(lists, [
      {
        method: 'POST',
        path: '/api/files/jobs/j-1/cancel',
        handler: () => {
          lists.active = [];
          lists.finished = [job({ state: 'cancelled' })];
          return { body: job({ state: 'cancelled' }) };
        },
      },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: /^Cancel saving/ }));
    const retry = await screen.findByRole('button', { name: /^Retry saving/ });
    await vi.waitFor(() => expect(retry).toHaveFocus());
  });

  it('a finished job is announced once in a polite live region', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const lists: Lists = { active: [job({ state: 'running', unit_number: '1' })], finished: [] };
      api(lists);
      mount();
      await screen.findByText('Chapter 1');
      lists.active = [];
      lists.finished = [job({ state: 'done', unit_number: '1' })];
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      const live = await screen.findByTestId('live-announcer');
      expect(live).toHaveAttribute('aria-live', 'polite');
      await vi.waitFor(() => expect(live.textContent).toBe('Chapter 1 saved'));
    } finally {
      vi.useRealTimers();
    }
  });
});
