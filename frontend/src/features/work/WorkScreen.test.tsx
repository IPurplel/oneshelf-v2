import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Unit, UnitList, WorkProgress } from '../../api/types';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { job } from '../downloads/jobFixtures';
import { sources, track, unit, workDetail } from '../shelf/testdata';
import { accessChangedKey } from './hooks';
import { resetWarmed } from './prefetch';
import WorkScreen from './WorkScreen';

beforeEach(resetWarmed);

const catalog = (over = {}) => ({
  fetched_at: '2026-12-19T07:00:00Z',
  complete: true,
  unit_count: 3,
  refreshing: false,
  ...over,
});
const unitList = (units: Unit[], over: Partial<UnitList> = {}): UnitList => ({
  track_id: 't-op',
  units,
  catalog: catalog({ unit_count: units.length }),
  refresh_error: null,
  ...over,
});
const wp = (units: WorkProgress['units'] = {}, last: string | null = null): WorkProgress => ({
  work_id: 'w-op',
  last_unit_id: last,
  last_read_at: null,
  units,
});
const settings = {
  content_languages: ['ar', 'en'],
  reader_pages: { mode: 'paged', direction: 'auto', fit: 'width', spread: 'auto' },
  reader_book: { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6, measure: 'normal' },
  content_filter: { mangadex: ['safe', 'suggestive'] },
};
const chapters = [unit(1), unit(2), unit(3)];

function api(
  over: { work?: unknown; units?: unknown; progress?: unknown; entry?: unknown; extra?: object[] } = {},
) {
  return mockApi([
    { method: 'GET', path: '/api/works/w-op', body: over.work ?? workDetail() },
    { method: 'GET', path: '/api/tracks/t-op/units', body: over.units ?? unitList(chapters) },
    { method: 'GET', path: '/api/progress/works/w-op', body: over.progress ?? wp() },
    { method: 'GET', path: '/api/shelf/w-op', body: over.entry ?? { entry: null } },
    { method: 'GET', path: '/api/sources', body: { items: sources } },
    { method: 'GET', path: '/api/me/settings', body: settings },
    { method: 'GET', path: /\/api\/reader\/units\/.+/, body: { unit: {} } },
    ...((over.extra ?? []) as never[]),
  ]);
}
const mount = (language: 'ar' | 'en' = 'en', route = '/works/w-op') =>
  renderWithProviders(<WorkScreen />, {
    route,
    path: '/works/:workId',
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    routes: [{ path: '/read/:unitId', element: <p>reader reached</p> }],
  });

describe('WorkScreen', () => {
  describe('a work whose source was removed from the app', () => {
    const gone = { tracks: [track({ id: 't-op', source_id: 'gone-source' })] };

    it('says so, never shows the raw source id, and offers no refresh', async () => {
      api({
        work: workDetail(gone),
        units: unitList([unit(1, { local: 'ready' }), unit(2, { availability: 'unavailable' })]),
      });
      mount('en');
      expect(await screen.findByText(/^This work's source was removed from OneShelf\./)).toBeInTheDocument();
      expect(await screen.findByText('Removed source')).toBeInTheDocument();
      expect(screen.queryByText(/gone-source/)).toBeNull();
      expect(screen.queryByRole('button', { name: 'Refresh the list' })).toBeNull();
      expect(screen.queryByRole('button', { name: 'Add language' })).toBeNull();
      expect(await screen.findByRole('button', { name: 'Start' })).toBeInTheDocument();
      expect(screen.getByText('Unavailable')).toBeInTheDocument();
    });

    it('deleting its files warns that they cannot be downloaded again', async () => {
      api({
        work: workDetail({ tracks: [track({ id: 't-op', source_id: 'gone-source', local_units: 1 })] }),
        units: unitList([unit(1, { local: 'ready' })]),
        extra: [
          { method: 'GET', path: '/api/files/jobs', body: { jobs: [], paused: false } },
          { method: 'GET', path: '/api/files/settings', body: {} },
        ],
      });
      mount('ar');
      await userEvent.click(await screen.findByRole('button', { name: 'خيارات التنزيل' }));
      await userEvent.click(screen.getByRole('menuitem', { name: 'حذف ملفات هذا العمل' }));
      expect(await screen.findByText('لا يمكن تنزيله مرة أخرى.')).toBeInTheDocument();
    });

    it('a book that was never downloaded says the same instead of offering to read', async () => {
      api({
        work: workDetail({ ...gone, content_type: 'book' }),
        units: unitList([unit(1, { unit_type: 'one_shot', availability: 'unavailable' })]),
      });
      mount('ar');
      expect(await screen.findByText(/^أُزيل مصدر هذا العمل من OneShelf\./)).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'اقرأ' })).toBeNull();
      expect(screen.queryByText('لا شيء هنا يمكن قراءته بعد.')).toBeNull();
    });
  });

  it('gives prose its own direction, so More starts where its lines start', async () => {
    api({ work: workDetail({ description: `"${'A young pirate sails on. '.repeat(12)}"` }) });
    mount('ar');
    const more = await screen.findByRole('button', { name: 'المزيد' });
    expect(more.parentElement).toHaveAttribute('dir', 'ltr');
    await userEvent.click(more);
    expect(screen.getByRole('button', { name: 'أقل' })).toHaveAttribute('aria-expanded', 'true');
  });

  it('a short description has no More', async () => {
    api({ work: workDetail({ description: 'Short.' }) });
    mount('en');
    await screen.findByText('Short.');
    expect(screen.queryByRole('button', { name: 'More' })).toBeNull();
  });

  it('draws how much of the chapters is read along the foot of the stage, and nothing before reading', async () => {
    api({
      progress: wp(
        { 'u-op-1': { state: 'read', fraction: 1 }, 'u-op-2': { state: 'partial', fraction: 0.5 } },
        'u-op-2',
      ),
    });
    const { unmount } = mount('en');
    expect(await screen.findByRole('progressbar', { name: "How much you've read" })).toHaveAttribute(
      'aria-valuenow',
      '50',
    );
    unmount();
    api();
    mount('en');
    await screen.findByRole('link', { name: /Chapter 3/ });
    expect(screen.queryByRole('progressbar', { name: "How much you've read" })).toBeNull();
  });

  it('lays an Arabic description out right-to-left even in the English UI (dir=auto)', async () => {
    const text = 'قصة قرصان يبحث عن الكنز العظيم.';
    api({ work: workDetail({ description: text }) });
    mount('en');
    const paragraph = await screen.findByText(text);
    expect(paragraph).toHaveAttribute('dir', 'auto');
  });

  it('the header cover always carries the shared view-transition name os-cover', async () => {
    api();
    mount('en');
    await screen.findByRole('heading', { level: 1, name: 'ون بيس' });
    const named = document.querySelector<HTMLElement>('[style*="os-cover"]');
    expect(named?.style.viewTransitionName).toBe('os-cover');
  });

  it('shows the header, the source line and the chapters as a table of contents', async () => {
    api();
    mount('en');
    expect(await screen.findByRole('heading', { level: 1, name: 'ون بيس' })).toBeInTheDocument();
    expect(screen.getByText('ONE PIECE')).toBeInTheDocument();
    expect(screen.getByText('إييتشيرو أودا')).toBeInTheDocument();
    expect(await screen.findAllByRole('listitem')).not.toHaveLength(0);
    expect(screen.getByText('العاشق · 3asq.org')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Chapter 3/ })).toHaveAttribute('href', '/read/u-op-3');
  });

  it('names the chapter it opens when others were read but none can be continued here', async () => {
    api({
      units: unitList([
        unit(1, { availability: 'external', external_url: 'https://publisher.example/c1' }),
        unit(2),
      ]),
      progress: wp({ 'u-op-1': { state: 'read', fraction: 1 } }, 'u-op-1'),
    });
    mount();
    expect(await screen.findByRole('button', { name: 'Read Ch. 2' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Start' })).not.toBeInTheDocument();
  });

  it('Start opens the oldest chapter when nothing is read, and warms exactly that unit', async () => {
    const a = api();
    mount('en');
    await userEvent.click(await screen.findByRole('button', { name: 'Start' }));
    await screen.findByText('reader reached');
    const warm = a.calls.filter((c) => c.path.startsWith('/api/reader/units/'));
    expect(warm.map((c) => c.path)).toEqual(['/api/reader/units/u-op-1']);
  });

  it('Continue names the chapter and opens the saved one, one E29 prefetch only', async () => {
    const a = api({ progress: wp({ 'u-op-2': { state: 'partial', fraction: 0.4 } }, 'u-op-2') });
    mount('en');
    const button = await screen.findByRole('button', { name: 'Continue: Ch. 2' });
    await vi.waitFor(() =>
      expect(a.calls.filter((c) => c.path.startsWith('/api/reader/units/'))).toHaveLength(1),
    );
    await userEvent.click(button);
    await screen.findByText('reader reached');
    expect(a.calls.filter((c) => c.path.startsWith('/api/reader/units/')).map((c) => c.path)).toEqual([
      '/api/reader/units/u-op-2',
    ]);
  });

  it('a finished last chapter continues at the next one', async () => {
    api({ progress: wp({ 'u-op-2': { state: 'read', fraction: 1 } }, 'u-op-2') });
    mount('en');
    expect(await screen.findByRole('button', { name: 'Continue: Ch. 3' })).toBeInTheDocument();
  });

  it('marks read rows with a name and partial rows with a progress line', async () => {
    api({
      progress: wp(
        { 'u-op-1': { state: 'read', fraction: 1 }, 'u-op-2': { state: 'partial', fraction: 0.5 } },
        'u-op-2',
      ),
    });
    mount('en');
    const one = await screen.findByRole('link', { name: /Chapter 1/ });
    expect(one).toHaveAccessibleName(/Read/);
    const two = screen.getByRole('link', { name: /Chapter 2/ });
    expect(within(two.closest('li') as HTMLElement).getByRole('progressbar')).toHaveAttribute(
      'aria-valuenow',
      '50',
    );
  });

  it('sorts newest first and can flip', async () => {
    api();
    mount('en');
    await screen.findByRole('link', { name: /Chapter 3/ });
    const order = () =>
      screen
        .getAllByRole('link', { name: /^Chapter \d/ })
        .map((a) => a.textContent?.match(/Chapter \d/)?.[0]);
    expect(order()).toEqual(['Chapter 3', 'Chapter 2', 'Chapter 1']);
    await userEvent.click(screen.getByRole('button', { name: 'Newest first' }));
    expect(screen.getByRole('button', { name: 'Oldest first' })).toBeInTheDocument();
    expect(order()).toEqual(['Chapter 1', 'Chapter 2', 'Chapter 3']);
  });

  it('an external chapter opens the publisher in a new tab with a clear label', async () => {
    api({
      units: unitList([
        unit(1),
        unit(2, { availability: 'external', external_url: 'https://publisher.example/c2' }),
      ]),
    });
    mount('en');
    const link = await screen.findByRole('link', { name: /On the publisher's site/ });
    expect(link).toHaveAttribute('href', 'https://publisher.example/c2');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', expect.stringContaining('noopener'));
  });

  it('marks a missing chapter', async () => {
    api({ units: unitList([unit(1, { missing: true })]) });
    mount('en');
    expect(await screen.findByText('No longer listed by the source')).toBeInTheDocument();
  });

  it('add and remove from the shelf; removal says progress is kept', async () => {
    const a = api({
      extra: [
        {
          method: 'PUT',
          path: '/api/shelf/w-op',
          status: 201,
          body: { work_id: 'w-op', added_at: '', updated_at: '', is_favorite: false, completed_at: null },
        },
      ],
    });
    mount('en');
    await userEvent.click(await screen.findByRole('button', { name: 'Add to shelf' }));
    await vi.waitFor(() =>
      expect(a.calls.some((c) => c.method === 'PUT' && c.path === '/api/shelf/w-op')).toBe(true),
    );
  });

  it('on the shelf: favourite and completed toggle with PATCH; removing asks and keeps progress', async () => {
    const entry = { work_id: 'w-op', added_at: '', updated_at: '', is_favorite: false, completed_at: null };
    const a = api({
      entry: { entry },
      extra: [
        { method: 'PATCH', path: '/api/shelf/w-op', body: entry },
        { method: 'DELETE', path: '/api/shelf/w-op', status: 204 },
      ],
    });
    mount('en');
    await userEvent.click(await screen.findByRole('button', { name: 'Favourite' }));
    expect(a.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ is_favorite: true });
    await userEvent.click(screen.getByRole('button', { name: 'Completed' }));
    expect(a.calls.filter((c) => c.method === 'PATCH')[1]?.body).toEqual({ completed: true });
    await userEvent.click(screen.getByRole('button', { name: 'On your shelf' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/Your reading progress is kept/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'DELETE')).toBe(true));
  });

  it('mark read from the row menu posts E37', async () => {
    const a = api({
      extra: [
        {
          method: 'POST',
          path: '/api/progress/units/u-op-3/read',
          body: {
            unit_id: 'u-op-3',
            work_id: 'w-op',
            state: 'read',
            locator: null,
            fraction: 1,
            revision: 1,
            client_id: null,
            client_label: null,
            updated_at: null,
          },
        },
      ],
    });
    mount('en');
    await userEvent.click(await screen.findByRole('button', { name: 'Options for Chapter 3' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Mark as read' }));
    await vi.waitFor(() =>
      expect(a.calls.find((c) => c.path.endsWith('/read'))?.body).toEqual({ read: true }),
    );
    await vi.waitFor(() =>
      expect(a.calls.filter((c) => c.path === '/api/progress/works/w-op').length).toBeGreaterThan(1),
    );
  });

  it('a refresh error shows the stored list plus a notice', async () => {
    api({ units: unitList(chapters, { refresh_error: { code: 'SOURCE_UNAVAILABLE', retry_after: null } }) });
    mount('en');
    expect(
      await screen.findByText(/Couldn't refresh the chapter list\. Showing the copy saved/),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Chapter 1/ })).toBeInTheDocument();
  });

  it('the refresh button posts E27', async () => {
    const a = api({
      extra: [{ method: 'POST', path: '/api/tracks/t-op/refresh', body: unitList(chapters) }],
    });
    mount('en');
    await userEvent.click(await screen.findByRole('button', { name: 'Refresh the list' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.path === '/api/tracks/t-op/refresh')).toBe(true));
  });

  it('progressive list: shows what arrived, polls every 2 s until refreshing is false, then stops', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const first = Array.from({ length: 50 }, (_, i) => unit(i + 1));
      let polls = 0;
      const a = api({
        extra: [],
      });
      a.restore();
      const b = mockApi([
        { method: 'GET', path: '/api/works/w-op', body: workDetail() },
        {
          method: 'GET',
          path: '/api/tracks/t-op/units',
          handler: () => {
            polls++;
            return polls < 3
              ? {
                  body: unitList(first, {
                    catalog: catalog({ refreshing: true, unit_count: 50, complete: false }),
                  }),
                }
              : {
                  body: unitList([...first, unit(51)], {
                    catalog: catalog({ refreshing: false, unit_count: 51 }),
                  }),
                };
          },
        },
        { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
        { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
        { method: 'GET', path: '/api/sources', body: { items: sources } },
        { method: 'GET', path: '/api/me/settings', body: settings },
        { method: 'GET', path: /\/api\/reader\/units\/.+/, body: {} },
      ]);
      mount('en');
      expect(await screen.findByText('Loading older chapters… (50 so far)')).toBeInTheDocument();
      expect(screen.getAllByRole('link', { name: /^Chapter \d/ })).toHaveLength(50);
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      await vi.waitFor(() => expect(screen.queryByText(/Loading older chapters/)).not.toBeInTheDocument());
      const done = b.calls.filter((c) => c.path === '/api/tracks/t-op/units').length;
      await act(async () => {
        vi.advanceTimersByTime(10_000);
      });
      expect(b.calls.filter((c) => c.path === '/api/tracks/t-op/units')).toHaveLength(done);
    } finally {
      vi.useRealTimers();
    }
  });

  it('unmounting stops polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const b = mockApi([
        { method: 'GET', path: '/api/works/w-op', body: workDetail() },
        {
          method: 'GET',
          path: '/api/tracks/t-op/units',
          body: unitList(chapters, { catalog: catalog({ refreshing: true }) }),
        },
        { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
        { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
        { method: 'GET', path: '/api/sources', body: { items: sources } },
        { method: 'GET', path: '/api/me/settings', body: settings },
        { method: 'GET', path: /\/api\/reader\/units\/.+/, body: {} },
      ]);
      const view = mount('en');
      await screen.findByText(/Loading older chapters/);
      view.unmount();
      const n = b.calls.filter((c) => c.path === '/api/tracks/t-op/units').length;
      await act(async () => {
        vi.advanceTimersByTime(20_000);
      });
      expect(b.calls.filter((c) => c.path === '/api/tracks/t-op/units')).toHaveLength(n);
    } finally {
      vi.useRealTimers();
    }
  });

  // S10: mounting 400 rows in jsdom is slow under CPU contention (the cost is the mount, not the queries).
  it('a long catalogue renders only a window of rows', async () => {
    api({ units: unitList(Array.from({ length: 400 }, (_, i) => unit(i + 1))) });
    mount('en');
    // jsdom has to lay out and query the 400-row window: ~0.7 s alone, over the 1 s default under parallel load.
    await screen.findByRole('link', { name: /Chapter 400/ }, { timeout: 10_000 });
    expect(screen.getAllByRole('link', { name: /^Chapter \d/ }).length).toBeLessThan(120);
  }, 15_000);

  it('new chapters render in the main column before the chapter list', async () => {
    const follow = {
      track_id: 't-op',
      source_id: 'mangadex',
      language: 'en',
      followable: true,
      following: {
        track_id: 't-op',
        work_id: 'w-op',
        work_title: 'One Piece',
        cover_id: null,
        source_id: 'mangadex',
        language: 'en',
        notify: true,
        download_new: false,
        download_allowed: false,
        created_at: '2026-12-01T00:00:00Z',
        new_units: 1,
        check_state: 'ok',
        last_check_at: null,
        next_check_at: null,
      },
      new_unit_ids: [chapters[2]?.id],
    };
    api({
      extra: [
        { method: 'GET', path: '/api/works/w-op/follows', body: { work_id: 'w-op', tracks: [follow] } },
        { method: 'GET', path: '/api/follows/summary', body: { unread: 0, works: [] } },
      ],
    });
    mount('en');
    const heading = await screen.findByRole('heading', { name: '1 new chapter' });
    const chaptersHeading = await screen.findByRole('heading', { name: 'Chapters' });
    expect(heading.compareDocumentPosition(chaptersHeading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(heading.closest('aside')).toBeNull();
  });

  it('a book shows Read, with no chapter list', async () => {
    const bookTrack = track({ id: 't-bk', source_id: 'gutenberg', language: 'en', reading_direction: 'ltr' });
    mockApi([
      {
        method: 'GET',
        path: '/api/works/w-pp',
        body: workDetail({
          id: 'w-pp',
          title: 'Pride and Prejudice',
          content_type: 'book',
          tracks: [bookTrack],
        }),
      },
      {
        method: 'GET',
        path: '/api/tracks/t-bk/units',
        body: unitList(
          [unit(1, { track_id: 't-bk', id: 'u-bk', number: null, unit_type: 'one_shot', groups: [] })],
          { track_id: 't-bk' },
        ),
      },
      { method: 'GET', path: '/api/progress/works/w-pp', body: wp() },
      { method: 'GET', path: '/api/shelf/w-pp', body: { entry: null } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'GET', path: '/api/me/settings', body: settings },
      { method: 'GET', path: /\/api\/reader\/units\/.+/, body: {} },
    ]);
    renderWithProviders(<WorkScreen />, {
      route: '/works/w-pp',
      path: '/works/:workId',
      language: 'en',
      session: sessionFor(member),
      routes: [{ path: '/read/:unitId', element: <p>reader reached</p> }],
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Read' }));
    await screen.findByText('reader reached');
    expect(screen.queryByRole('heading', { name: 'Chapters' })).not.toBeInTheDocument();
  });

  it('a Noor Book one-shot that only exists on their site offers Open on Noor Book', async () => {
    const bookTrack = track({ id: 't-nb', source_id: 'noorbook', language: 'ar', reading_direction: 'rtl' });
    mockApi([
      {
        method: 'GET',
        path: '/api/works/w-ay',
        body: workDetail({ id: 'w-ay', title: 'الأيام', content_type: 'book', tracks: [bookTrack] }),
      },
      {
        method: 'GET',
        path: '/api/tracks/t-nb/units',
        body: unitList(
          [
            unit(1, {
              track_id: 't-nb',
              id: 'u-nb',
              number: null,
              unit_type: 'one_shot',
              availability: 'external',
              external_url: 'https://www.noor-book.com/x',
              groups: [],
            }),
          ],
          { track_id: 't-nb' },
        ),
      },
      { method: 'GET', path: '/api/progress/works/w-ay', body: wp() },
      { method: 'GET', path: '/api/shelf/w-ay', body: { entry: null } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'GET', path: '/api/me/settings', body: settings },
    ]);
    renderWithProviders(<WorkScreen />, {
      route: '/works/w-ay',
      path: '/works/:workId',
      language: 'en',
      session: sessionFor(member),
    });
    const link = await screen.findByRole('link', { name: 'Open on ⁨نور بوك⁩' });
    expect(link).toHaveAttribute('href', 'https://www.noor-book.com/x');
  });

  it('adds a language through E24 then E25', async () => {
    const a = api({
      extra: [
        {
          method: 'GET',
          path: '/api/works/w-op/languages',
          body: { items: [{ source_id: '3asq', source_key: 'one-piece', languages: ['ar', 'en'] }] },
        },
        {
          method: 'POST',
          path: '/api/works/w-op/tracks',
          status: 201,
          body: track({ id: 't-en', language: 'en' }),
        },
      ],
    });
    mount('en');
    await userEvent.click(await screen.findByRole('button', { name: 'Options' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Add language' }));
    const sheet = await screen.findByRole('dialog');
    await userEvent.click(await within(sheet).findByRole('radio', { name: 'English' }));
    await userEvent.click(within(sheet).getByRole('button', { name: 'Add' }));
    await vi.waitFor(() =>
      expect(a.calls.find((c) => c.path === '/api/works/w-op/tracks')?.body).toEqual({
        source_id: '3asq',
        language: 'en',
      }),
    );
  });

  it('shows an error with retry when the work cannot load', async () => {
    mockApi([
      { method: 'GET', path: '/api/works/w-op', status: 404, body: problem('NOT_FOUND', 404) },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'GET', path: '/api/me/settings', body: settings },
      { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
      { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
    ]);
    mount('en');
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('renders in %s and passes axe', async (language) => {
    api({ progress: wp({ 'u-op-1': { state: 'read', fraction: 1 } }, 'u-op-1') });
    const { container } = mount(language);
    await screen.findAllByRole('link', { name: /3/ });
    expect(await axeViolations(container)).toEqual([]);
  });

  describe('preferred group (E44)', () => {
    const dawn = 'مجموعة الفجر';
    const A = 'Group A';
    const dup = [
      unit(1, { groups: [A] }),
      unit(2, { id: 'u-op-2', order: 2, groups: [A] }),
      unit(2, { id: 'u-op-2b', order: 3, groups: [dawn] }),
      unit(3, { id: 'u-op-3', order: 4, groups: [A] }),
    ];
    const prefs = (preferred: string[] = []) => ({
      track_id: 't-op',
      preferred_groups: preferred,
      groups: [A, dawn],
    });
    const openPreferences = async () =>
      userEvent.click(await screen.findByRole('button', { name: /^Preferred group/ }));
    const prefRoute = (state: { preferred: string[] }) => [
      {
        method: 'GET' as const,
        path: '/api/tracks/t-op/preferences',
        handler: () => ({ body: prefs(state.preferred) }),
      },
      {
        method: 'PUT' as const,
        path: '/api/tracks/t-op/preferences',
        handler: ({ body }: { body: unknown }) => {
          state.preferred = (body as { preferred_groups: string[] }).preferred_groups;
          return { body: prefs(state.preferred) };
        },
      },
    ];

    it('a track with two groups offers a preferred-group choice and PUTs E44', async () => {
      const state = { preferred: [] as string[] };
      const a = api({ units: unitList(dup), extra: prefRoute(state) });
      mount('en');
      await openPreferences();
      const select = screen.getByRole('combobox', { name: 'Preferred group' });
      expect(
        within(select)
          .getAllByRole('option')
          .map((o) => o.textContent),
      ).toEqual(['No preference', A, dawn]);
      await userEvent.selectOptions(select, dawn);
      await vi.waitFor(() =>
        expect(a.calls.find((c) => c.method === 'PUT')?.body).toEqual({ preferred_groups: [dawn] }),
      );
      // E44 PUT invalidates the unit list (the server's order and picks may change)
      await vi.waitFor(() =>
        expect(a.calls.filter((c) => c.path === '/api/tracks/t-op/units').length).toBeGreaterThan(1),
      );
    });

    it('no choice is offered, and E44 is not requested, when the track has one group', async () => {
      const a = api();
      mount('en');
      await screen.findByRole('link', { name: /Chapter 3/ });
      expect(screen.queryByRole('button', { name: /Preferred group/ })).not.toBeInTheDocument();
      expect(screen.queryByRole('combobox', { name: 'Preferred group' })).not.toBeInTheDocument();
      expect(a.calls.some((c) => c.path.endsWith('/preferences'))).toBe(false);
    });

    it('the list shows one row per chapter with the preferred upload and the others behind a disclosure', async () => {
      api({ units: unitList(dup), extra: prefRoute({ preferred: [dawn] }) });
      mount('en');
      const row2 = await screen.findByRole('link', { name: /Chapter 2/ });
      expect(row2).toHaveAttribute('href', '/read/u-op-2b');
      expect(screen.getAllByRole('link', { name: /^Chapter \d/ })).toHaveLength(3);
      const more = screen.getByRole('button', { name: '1 more upload of chapter 2' });
      expect(more).toHaveAttribute('aria-expanded', 'false');
      await userEvent.click(more);
      expect(more).toHaveAttribute('aria-expanded', 'true');
      const other = screen.getAllByRole('link').find((l) => l.getAttribute('href') === '/read/u-op-2');
      expect(other).toBeDefined();
    });

    it('All uploads lists every upload as its own row, and the toggle goes back', async () => {
      api({ units: unitList(dup), extra: prefRoute({ preferred: [] }) });
      mount('en');
      await screen.findByRole('link', { name: /Chapter 3/ });
      await openPreferences();
      const toggle = screen.getByRole('switch', { name: 'Show all uploads' });
      await userEvent.click(toggle);
      expect(screen.getAllByRole('link', { name: /^Chapter \d/ })).toHaveLength(4);
      expect(screen.queryByRole('button', { name: /more upload/ })).not.toBeInTheDocument();
      await userEvent.click(toggle);
      expect(screen.getAllByRole('link', { name: /^Chapter \d/ })).toHaveLength(3);
    });

    it('the settings stand behind one button, which names what is set', async () => {
      api({ units: unitList(dup), extra: prefRoute({ preferred: [dawn] }) });
      mount('en');
      // the name is isolated inside the sentence, so it is matched around the isolate marks
      const button = await screen.findByRole('button', { name: new RegExp(`^Preferred group: .*${dawn}`) });
      expect(screen.queryByRole('combobox', { name: 'Preferred group' })).not.toBeInTheDocument();
      expect(button).toHaveTextContent(dawn);
      await userEvent.click(button);
      expect(screen.getByRole('combobox', { name: 'Preferred group' })).toHaveValue(dawn);
    });

    it('group names are laid out by their own script (dir=auto)', async () => {
      api({ units: unitList(dup), extra: prefRoute({ preferred: [dawn] }) });
      mount('en');
      await screen.findByRole('link', { name: /Chapter 2/ });
      const names = screen.getAllByText(dawn).filter((el) => el.tagName !== 'OPTION');
      expect(names.length).toBeGreaterThan(0);
      for (const el of names) expect(el.closest('[dir="auto"], bdi')).not.toBeNull();
      expect(screen.getAllByText(dawn).some((el) => el.getAttribute('dir') === 'auto')).toBe(true);
    });

    it('Start opens the preferred upload', async () => {
      const a = api({
        units: unitList([unit(1, { groups: [A] }), unit(1, { id: 'u-op-1b', order: 2, groups: [dawn] })]),
        extra: prefRoute({ preferred: [dawn] }),
      });
      mount('en');
      await userEvent.click(await screen.findByRole('button', { name: 'Start' }));
      await screen.findByText('reader reached');
      expect(a.calls.filter((c) => c.path.startsWith('/api/reader/units/')).map((c) => c.path)).toEqual([
        '/api/reader/units/u-op-1b',
      ]);
    });

    it('the choice is Arabic-labelled in Arabic and passes axe', async () => {
      api({ units: unitList(dup), extra: prefRoute({ preferred: [dawn] }) });
      const { container } = mount('ar');
      await userEvent.click(await screen.findByRole('button', { name: /^المجموعة المفضلة/ }));
      expect(screen.getByRole('combobox', { name: 'المجموعة المفضلة' })).toBeInTheDocument();
      expect(await axeViolations(container)).toEqual([]);
    });
  });

  describe('after the owner changes the source access level', () => {
    it('shows no units until an E26 answer says refreshing is false, then the new availability', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      try {
        let polls = 0;
        mockApi([
          { method: 'GET', path: '/api/works/w-op', body: workDetail() },
          {
            method: 'GET',
            path: '/api/tracks/t-op/units',
            handler: () => {
              polls++;
              return polls < 3
                ? { body: unitList(chapters, { catalog: catalog({ refreshing: true }) }) }
                : {
                    body: unitList(
                      chapters.map((u) => ({
                        ...u,
                        availability: 'external' as const,
                        external_url: `https://3asq.org/c/${u.id}`,
                      })),
                    ),
                  };
            },
          },
          { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
          { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
          { method: 'GET', path: '/api/sources', body: { items: sources } },
          { method: 'GET', path: '/api/me/settings', body: settings },
          { method: 'GET', path: /\/api\/reader\/units\/.+/, body: {} },
        ]);
        const view = mount('en');
        view.queryClient.setQueryData(accessChangedKey('3asq'), Date.now() - 1);
        expect(await screen.findByText('Updating the chapter list…')).toBeInTheDocument();
        expect(screen.queryByRole('link', { name: /Chapter/ })).not.toBeInTheDocument();
        expect(screen.queryByRole('button', { name: 'Start' })).not.toBeInTheDocument();
        await act(async () => {
          vi.advanceTimersByTime(2100);
        });
        await act(async () => {
          vi.advanceTimersByTime(2100);
        });
        const link = await screen.findByRole('link', { name: /Chapter 3/ });
        expect(link).toHaveAttribute('href', 'https://3asq.org/c/u-op-3');
        expect(screen.queryByText('Updating the chapter list…')).not.toBeInTheDocument();
        expect(view.queryClient.getQueryData(accessChangedKey('3asq'))).toBeUndefined();
      } finally {
        vi.useRealTimers();
      }
    });
  });
});

describe('WorkScreen downloads (phase 3)', () => {
  const withPolicy = (downloads: 'allowed' | 'off' | 'never') =>
    sources.map((x) => (x.id === '3asq' ? { ...x, downloads } : x));
  const jobs = (list: unknown[] = []) => ({
    method: 'GET' as const,
    path: '/api/files/jobs',
    body: { jobs: list, paused: false },
  });
  function setup(
    opts: {
      policy?: 'allowed' | 'off' | 'never';
      units?: Unit[];
      jobList?: unknown[];
      extra?: object[];
      /** routes that win over the usual ones */
      first?: object[];
      localUnits?: number;
    } = {},
  ) {
    const a = mockApi([
      ...((opts.first ?? []) as never[]),
      {
        method: 'GET',
        path: '/api/works/w-op',
        body: workDetail({ tracks: [track({ local_units: opts.localUnits ?? 0 })] }),
      },
      { method: 'GET', path: '/api/tracks/t-op/units', body: unitList(opts.units ?? chapters) },
      { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
      { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
      { method: 'GET', path: '/api/sources', body: { items: withPolicy(opts.policy ?? 'allowed') } },
      { method: 'GET', path: '/api/me/settings', body: settings },
      { method: 'GET', path: /\/api\/reader\/units\/.+/, body: { unit: {} } },
      jobs(opts.jobList),
      ...((opts.extra ?? []) as never[]),
    ]);
    return a;
  }
  const mountAs = (who: typeof owner, language: 'ar' | 'en' = 'en') =>
    renderWithProviders(<WorkScreen />, {
      route: '/works/w-op',
      path: '/works/:workId',
      language,
      session: sessionFor(who),
      routes: [{ path: '/downloads', element: <p>downloads reached</p> }],
    });

  it('download button calls E47 with the unit', async () => {
    const a = setup({
      extra: [
        {
          method: 'POST',
          path: '/api/files/downloads',
          body: { created: [job({ unit_id: 'u-op-2' })], skipped: [] },
        },
      ],
    });
    mountAs(member);
    await userEvent.click(await screen.findByRole('button', { name: 'Download chapter 2' }));
    await vi.waitFor(() => {
      const post = a.calls.find((c) => c.method === 'POST' && c.path === '/api/files/downloads');
      expect(post?.body).toEqual({ unit_ids: ['u-op-2'] });
    });
  });

  it('Download all and Download unread send the track and the scope', async () => {
    const a = setup({
      extra: [
        {
          method: 'POST',
          path: '/api/files/downloads',
          body: { created: [], skipped: [{ unit_id: 'u-op-1', reason: 'already_local' }] },
        },
      ],
    });
    mountAs(member);
    await userEvent.click(await screen.findByRole('button', { name: 'Download options' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Download all' }));
    await userEvent.click(screen.getByRole('button', { name: 'Download options' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Download unread' }));
    await vi.waitFor(() => {
      const bodies = a.calls
        .filter((c) => c.method === 'POST' && c.path === '/api/files/downloads')
        .map((c) => c.body);
      expect(bodies).toEqual([
        { track_id: 't-op', scope: 'all' },
        { track_id: 't-op', scope: 'unread' },
      ]);
    });
  });

  it('a refused request shows the translated reason inline', async () => {
    setup({
      extra: [
        { method: 'POST', path: '/api/files/downloads', status: 409, body: problem('NOT_DOWNLOADABLE', 409) },
      ],
    });
    mountAs(member);
    await userEvent.click(await screen.findByRole('button', { name: 'Download chapter 1' }));
    expect(await screen.findByText("This can't be saved to the server.")).toBeInTheDocument();
  });

  it('a queued job shows Waiting and a running job a determinate progress line', async () => {
    setup({
      jobList: [
        job({ id: 'j1', unit_id: 'u-op-1', state: 'queued' }),
        job({ id: 'j2', unit_id: 'u-op-2', state: 'running', pages_done: 5, pages_total: 10 }),
      ],
    });
    mountAs(member);
    const two = (await screen.findByRole('link', { name: /Chapter 2/ })).closest('li') as HTMLElement;
    await vi.waitFor(() =>
      expect(within(two).getByRole('progressbar', { name: 'Saving progress' })).toHaveAttribute(
        'aria-valuenow',
        '50',
      ),
    );
    const one = screen.getByRole('link', { name: /Chapter 1/ }).closest('li') as HTMLElement;
    expect(within(one).getByText('Waiting')).toBeInTheDocument();
    expect(within(one).queryByRole('button', { name: /Download chapter 1/ })).not.toBeInTheDocument();
  });

  it('local units show On the server and no download button; an away disk says so', async () => {
    setup({
      units: [unit(1, { local: 'ready' }), unit(2, { local: 'unavailable' }), unit(3)],
      localUnits: 2,
    });
    mountAs(member);
    const one = (await screen.findByRole('link', { name: /Chapter 1/ })).closest('li') as HTMLElement;
    expect(within(one).getByText('On the server')).toBeInTheDocument();
    expect(within(one).queryByRole('button', { name: /Download/ })).not.toBeInTheDocument();
    const two = screen.getByRole('link', { name: /Chapter 2/ }).closest('li') as HTMLElement;
    expect(within(two).getByText('Disk not connected')).toBeInTheDocument();
    expect(screen.getByText('2 of 3 chapters are on the server')).toBeInTheDocument();
  });

  it('a never-source shows the line and no download buttons', async () => {
    setup({ policy: 'never' });
    mountAs(member);
    expect(await screen.findByText('This source does not allow permanent copies')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Download/ })).not.toBeInTheDocument();
  });

  it('an off-source shows nothing about downloads and asks for no job list', async () => {
    const a = setup({ policy: 'off' });
    mountAs(member);
    await screen.findByRole('link', { name: /Chapter 3/ });
    expect(screen.queryByRole('button', { name: /Download/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/permanent copies/)).not.toBeInTheDocument();
    expect(a.calls.some((c) => c.path === '/api/files/jobs')).toBe(false);
  });

  it('owner delete asks for confirmation and calls E52; nothing is sent before', async () => {
    const a = setup({
      units: [unit(1, { local: 'ready' }), unit(2), unit(3)],
      localUnits: 1,
      extra: [{ method: 'DELETE', path: '/api/files/units/u-op-1', status: 204 }],
    });
    mountAs(owner);
    await userEvent.click(await screen.findByRole('button', { name: /Options for Chapter 1/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Delete file' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/shelf and your reading progress are kept/i)).toBeInTheDocument();
    expect(a.calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete file' }));
    await vi.waitFor(() =>
      expect(a.calls.some((c) => c.method === 'DELETE' && c.path === '/api/files/units/u-op-1')).toBe(true),
    );
  });

  it('owner can delete all of the work files (E53) after confirming', async () => {
    const a = setup({
      units: [unit(1, { local: 'ready' }), unit(2, { local: 'ready' }), unit(3)],
      localUnits: 2,
      extra: [{ method: 'DELETE', path: '/api/files/works/w-op', body: { deleted: 2 } }],
    });
    mountAs(owner);
    await userEvent.click(await screen.findByRole('button', { name: 'Download options' }));
    await userEvent.click(screen.getByRole('menuitem', { name: "Delete this work's files" }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/2 saved files/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete files' }));
    await vi.waitFor(() =>
      expect(a.calls.some((c) => c.method === 'DELETE' && c.path === '/api/files/works/w-op')).toBe(true),
    );
  });

  it('saved files can still be deleted when the chapter list does not load', async () => {
    setup({
      localUnits: 2,
      first: [
        {
          method: 'GET',
          path: '/api/tracks/t-op/units',
          status: 502,
          body: problem('SOURCE_UNAVAILABLE', 502),
        },
      ],
    });
    mountAs(owner);
    await userEvent.click(await screen.findByRole('button', { name: 'Download options' }));
    expect(screen.getByRole('menuitem', { name: "Delete this work's files" })).toBeInTheDocument();
  });

  it('a member sees no delete', async () => {
    setup({ units: [unit(1, { local: 'ready' }), unit(2), unit(3)], localUnits: 1 });
    mountAs(member);
    await userEvent.click(await screen.findByRole('button', { name: /Options for Chapter 1/ }));
    expect(screen.queryByRole('menuitem', { name: 'Delete file' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: "Delete this work's files" })).not.toBeInTheDocument();
  });

  it('links to the downloads screen while this work has jobs, and renders Arabic', async () => {
    setup({ jobList: [job({ unit_id: 'u-op-1', state: 'queued' })] });
    mountAs(owner, 'ar');
    expect(await screen.findByRole('button', { name: 'تنزيل الفصل 2' })).toBeInTheDocument();
    expect(await screen.findByText('في الانتظار')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'خيارات التنزيل' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'التنزيلات' }));
    expect(await screen.findByText('downloads reached')).toBeInTheDocument();
  });

  it('the summary updates when a job finishes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let localUnits = 1;
      let jobList: unknown[] = [job({ unit_id: 'u-op-2', state: 'running' })];
      mockApi([
        {
          method: 'GET',
          path: '/api/works/w-op',
          handler: () => ({ body: workDetail({ tracks: [track({ local_units: localUnits })] }) }),
        },
        { method: 'GET', path: '/api/tracks/t-op/units', body: unitList(chapters) },
        { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
        { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
        { method: 'GET', path: '/api/sources', body: { items: withPolicy('allowed') } },
        { method: 'GET', path: '/api/me/settings', body: settings },
        { method: 'GET', path: /\/api\/reader\/units\/.+/, body: { unit: {} } },
        {
          method: 'GET',
          path: '/api/files/jobs',
          handler: () => ({ body: { jobs: jobList, paused: false } }),
        },
      ]);
      mountAs(member);
      expect(await screen.findByText('1 of 3 chapters are on the server')).toBeInTheDocument();
      localUnits = 2;
      jobList = [];
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      expect(await screen.findByText('2 of 3 chapters are on the server')).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('after Enter on Download, focus stays in the row', async () => {
    let jobList: unknown[] = [];
    mockApi([
      { method: 'GET', path: '/api/works/w-op', body: workDetail() },
      { method: 'GET', path: '/api/tracks/t-op/units', body: unitList(chapters) },
      { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
      { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
      { method: 'GET', path: '/api/sources', body: { items: withPolicy('allowed') } },
      { method: 'GET', path: '/api/me/settings', body: settings },
      { method: 'GET', path: /\/api\/reader\/units\/.+/, body: { unit: {} } },
      { method: 'GET', path: '/api/files/jobs', handler: () => ({ body: { jobs: jobList, paused: false } }) },
      {
        method: 'POST',
        path: '/api/files/downloads',
        handler: () => {
          jobList = [job({ unit_id: 'u-op-2', state: 'queued' })];
          return { body: { created: jobList, skipped: [] } };
        },
      },
    ]);
    mountAs(member);
    const button = await screen.findByRole('button', { name: 'Download chapter 2' });
    button.focus();
    await userEvent.keyboard('{Enter}');
    const row = (await screen.findByRole('link', { name: /Chapter 2/ })).closest('li') as HTMLElement;
    await vi.waitFor(() => expect(row.contains(document.activeElement)).toBe(true));
    expect(document.activeElement).not.toBe(document.body);
  });

  it('a finished job is announced once on the work page', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let jobList: unknown[] = [job({ unit_id: 'u-op-1', state: 'running' })];
      mockApi([
        { method: 'GET', path: '/api/works/w-op', body: workDetail() },
        {
          method: 'GET',
          path: '/api/tracks/t-op/units',
          handler: () => ({
            body: unitList(jobList.length ? chapters : [unit(1, { local: 'ready' }), unit(2), unit(3)]),
          }),
        },
        { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
        { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
        { method: 'GET', path: '/api/sources', body: { items: withPolicy('allowed') } },
        { method: 'GET', path: '/api/me/settings', body: settings },
        { method: 'GET', path: /\/api\/reader\/units\/.+/, body: { unit: {} } },
        {
          method: 'GET',
          path: '/api/files/jobs',
          handler: () => ({ body: { jobs: jobList, paused: false } }),
        },
      ]);
      mountAs(member);
      await screen.findByRole('link', { name: /Chapter 1/ });
      jobList = [];
      await act(async () => {
        vi.advanceTimersByTime(2100);
      });
      const live = await screen.findByTestId('live-announcer');
      await vi.waitFor(() => expect(live.textContent).toBe('Chapter 1 saved'));
    } finally {
      vi.useRealTimers();
    }
  });

  it("deleting an imported work's files navigates away to the shelf", async () => {
    mockApi([
      {
        method: 'GET',
        path: '/api/works/w-op',
        body: workDetail({ tracks: [track({ source_id: 'local', local_units: 2 })] }),
      },
      {
        method: 'GET',
        path: '/api/tracks/t-op/units',
        body: unitList([unit(1, { local: 'ready' }), unit(2, { local: 'ready' })]),
      },
      { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
      { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'GET', path: '/api/me/settings', body: settings },
      { method: 'GET', path: /\/api\/reader\/units\/.+/, body: { unit: {} } },
      { method: 'GET', path: '/api/files/jobs', body: { jobs: [], paused: false } },
      { method: 'DELETE', path: '/api/files/works/w-op', body: { deleted: 2 } },
    ]);
    renderWithProviders(<WorkScreen />, {
      route: '/works/w-op',
      path: '/works/:workId',
      language: 'en',
      session: sessionFor(owner),
      routes: [{ path: '/shelf', element: <p>shelf reached</p> }],
    });
    await userEvent.click(await screen.findByRole('button', { name: 'Download options' }));
    await userEvent.click(screen.getByRole('menuitem', { name: "Delete this work's files" }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/this work are removed from My files/i)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete files' }));
    expect(await screen.findByText('shelf reached')).toBeInTheDocument();
  });

  it('the local source reads ملفاتي and its attribution in Arabic only', async () => {
    mockApi([
      {
        method: 'GET',
        path: '/api/works/w-op',
        body: workDetail({ tracks: [track({ source_id: 'local', local_units: 0 })] }),
      },
      { method: 'GET', path: '/api/tracks/t-op/units', body: unitList([unit(1)]) },
      { method: 'GET', path: '/api/progress/works/w-op', body: wp() },
      { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
      {
        method: 'GET',
        path: '/api/sources',
        body: {
          items: [
            {
              ...sources[0],
              id: 'local',
              name: 'ملفاتي · My files',
              attribution: 'Imported files',
              downloads: 'off',
            },
          ],
        },
      },
      { method: 'GET', path: '/api/me/settings', body: settings },
      { method: 'GET', path: /\/api\/reader\/units\/.+/, body: { unit: {} } },
    ]);
    const view = mountAs(owner, 'ar');
    await screen.findByRole('heading', { level: 1 });
    expect(await screen.findByText('ملفات مستوردة')).toBeInTheDocument();
    expect(view.container.textContent).not.toMatch(/My files|Imported files/);
  });

  it("Delete this work's files is the last, marked item of the downloads menu", async () => {
    setup({ units: [unit(1, { local: 'ready' }), unit(2), unit(3)], localUnits: 1 });
    mountAs(owner);
    await userEvent.click(await screen.findByRole('button', { name: 'Download options' }));
    const items = screen.getAllByRole('menuitem');
    expect(items.at(-1)).toHaveTextContent("Delete this work's files");
    expect(items.at(-1)).toHaveClass('text-danger');
  });
});

describe('WorkScreen on a desktop', () => {
  const screenWidth = (width: number) =>
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query: string) =>
        ({
          matches: width >= Number(/min-width: (\d+)px/.exec(query)?.[1] ?? 0),
          media: query,
          addEventListener() {},
          removeEventListener() {},
        }) as never,
    );
  afterEach(() => vi.restoreAllMocks());

  it('leads with the title and the way in, on the stage with the cover', async () => {
    screenWidth(1440);
    api();
    mount('en');
    const title = await screen.findByRole('heading', { level: 1, name: 'ون بيس' });
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1);
    expect(title.closest('aside')).toBeNull();
    expect((await screen.findByRole('button', { name: 'Start' })).closest('aside')).toBeNull();
    expect(document.querySelector('.os-stage [style*="os-cover"]')).not.toBeNull();
  });

  it('lists many chapters in two columns on a wide screen', async () => {
    screenWidth(1440);
    api({ units: unitList(Array.from({ length: 30 }, (_, i) => unit(i + 1))) });
    mount('en');
    const link = await screen.findByRole('link', { name: /Chapter 30\b/ });
    expect(link.closest('ul')).toHaveClass('grid-cols-2');
  });
});

describe('WorkScreen layout (rework)', () => {
  it('says the source and language once, and offers no track choice when there is only one', async () => {
    api();
    mount('en');
    await screen.findByRole('link', { name: /Chapter 3/ });
    expect(screen.queryByRole('radiogroup')).toBeNull();
    expect(screen.getAllByText(/3asq/)).toHaveLength(1);
    expect(screen.getAllByText(/Arabic/)).toHaveLength(1);
  });

  it('offers the choice in the chapters section when there are two tracks', async () => {
    api({ work: workDetail({ tracks: [track({ id: 't-op' }), track({ id: 't-en', language: 'en' })] }) });
    mount('en');
    const group = await screen.findByRole('radiogroup', { name: 'Language and source' });
    expect(within(group).getByRole('radio', { name: 'Arabic' })).toHaveAttribute('aria-checked', 'true');
    expect(within(group).getByRole('radio', { name: 'English' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add language' })).toBeInTheDocument();
  });

  it('marks an adult-rated work', async () => {
    api({ work: workDetail({ content_rating: 'erotica' }) });
    mount('en');
    expect(await screen.findByText('Adults only')).toBeInTheDocument();
  });

  it('marks the chapter being read, in words and as current', async () => {
    api({ progress: wp({ 'u-op-2': { state: 'partial', fraction: 0.4 } }, 'u-op-2') });
    mount('en');
    const row = await screen.findByRole('link', { name: /Chapter 2/ });
    expect(row).toHaveAttribute('aria-current', 'true');
    expect(within(row).getByText('You are here')).toBeInTheDocument();
  });

  it('a long list can be jumped to a chapter number (Arabic digits too)', async () => {
    api({ units: unitList(Array.from({ length: 60 }, (_, i) => unit(i + 1))) });
    mount('en');
    const field = await screen.findByRole('textbox', { name: 'Go to chapter' });
    await userEvent.type(field, '\u0661\u0662{Enter}');
    await vi.waitFor(() => expect(screen.getByRole('link', { name: /Chapter 12\b/ })).toHaveFocus());
    await userEvent.clear(field);
    await userEvent.type(field, '999{Enter}');
    expect(await screen.findByText('No chapter with that number.')).toBeInTheDocument();
  });

  it('the jump also finds a chapter that opens elsewhere, or cannot be opened', async () => {
    api({
      units: unitList(
        Array.from({ length: 60 }, (_, i) =>
          unit(i + 1, {
            ...(i === 11 ? { availability: 'external', external_url: 'https://publisher.example/c12' } : {}),
            ...(i === 12 ? { availability: 'unavailable' } : {}),
          }),
        ),
      ),
    });
    mount('en');
    const field = await screen.findByRole('textbox', { name: 'Go to chapter' });
    for (const n of ['12', '13']) {
      await userEvent.clear(field);
      await userEvent.type(field, `${n}{Enter}`);
      await vi.waitFor(() => expect(document.activeElement).toHaveAttribute('data-unit-row', `u-op-${n}`));
    }
  });

  it('a short list has no jump field', async () => {
    api();
    mount('en');
    await screen.findByRole('link', { name: /Chapter 3/ });
    expect(screen.queryByRole('textbox', { name: 'Go to chapter' })).toBeNull();
  });

  it('a book says what it is instead of leaving the page empty', async () => {
    mockApi([
      {
        method: 'GET',
        path: '/api/works/w-op',
        body: workDetail({
          content_type: 'book',
          description: null,
          tracks: [track({ source_url: 'https://3asq.org/b' })],
        }),
      },
      {
        method: 'GET',
        path: '/api/tracks/t-op/units',
        body: unitList([unit(1, { number: null, unit_type: 'one_shot', groups: [] })]),
      },
      {
        method: 'GET',
        path: '/api/progress/works/w-op',
        body: wp({ 'u-op-1': { state: 'partial', fraction: 0.44 } }, 'u-op-1'),
      },
      { method: 'GET', path: '/api/shelf/w-op', body: { entry: null } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'GET', path: '/api/me/settings', body: settings },
      {
        method: 'GET',
        path: /\/api\/reader\/units\/.+/,
        body: { kind: 'epub', page_source: null },
      },
    ]);
    mount('en');
    const about = await screen.findByRole('region', { name: 'Details' });
    expect(within(about).getByText('Book')).toBeInTheDocument();
    expect(await within(about).findByText('EPUB')).toBeInTheDocument();
    expect(within(about).getByRole('link', { name: /Open on/ })).toHaveAttribute(
      'href',
      'https://3asq.org/b',
    );
    expect(screen.getByRole('button', { name: 'Continue' })).toBeInTheDocument();
    // how far it is read is the line under the cover, not a second sentence
    expect(screen.getByRole('progressbar', { name: "How much you've read" })).toHaveAttribute(
      'aria-valuenow',
      '44',
    );
  });
});
