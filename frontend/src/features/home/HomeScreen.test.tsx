import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { FakeImage } from '../../test/fakeImage';
import { settingsBody } from '../settings/settings.fixtures';
import { continueItems, listing, shelfItems, sources } from '../shelf/testdata';
import { resetWarmed } from '../work/prefetch';
import HomeScreen from './HomeScreen';

/** The test window is as wide as a desktop; most of this file is about the phone and tablet Home. */
const screenIs = (desktop: boolean) =>
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: desktop && query.includes('1024px'),
        media: query,
        addEventListener() {},
        removeEventListener() {},
      }) as never,
  );

beforeEach(() => {
  resetWarmed();
  screenIs(false);
});

const withLatest = sources.map((s) =>
  s.id === '3asq' ? { ...s, capabilities: [...s.capabilities, 'latest' as const] } : s,
);
const latestPage = (items = ['ون بيس', 'قاتل الشياطين', 'هجوم العمالقة']) => ({
  source_id: '3asq',
  query: '',
  page: 1,
  items: items.map((title, i) =>
    listing({
      source_id: '3asq',
      source_key: `k-${i}`,
      title,
      creator: null,
      languages: ['ar'],
      content_rating: null,
      cover_id: i === items.length - 1 ? null : `c-${i}`,
    }),
  ),
  next_page: 2,
  resolved_from_url: false,
  hidden_by_filter: 0,
});
const routes = (extra: object[] = [], list = sources) => [
  { method: 'GET' as const, path: '/api/sources', body: { items: list } },
  { method: 'GET' as const, path: '/api/me/settings', body: settingsBody({ discover_sources: null }) },
  { method: 'GET' as const, path: '/api/progress/continue', body: { items: continueItems } },
  { method: 'GET' as const, path: '/api/shelf', body: { items: shelfItems } },
  { method: 'GET' as const, path: /\/api\/reader\/units\/.+/, body: { unit: { id: 'x' } } },
  ...(extra as never[]),
];
const mount = (language: 'ar' | 'en' = 'en', profile = member) =>
  renderWithProviders(<HomeScreen />, {
    route: '/',
    path: '/',
    language,
    session: sessionFor(profile),
    routes: [{ path: '/search', element: <p>search reached</p> }],
  });

describe('HomeScreen', () => {
  it('opens on Continue reading; the title is the profile name, not a greeting', async () => {
    mockApi(routes());
    mount('en');
    expect(screen.getByRole('heading', { level: 1, name: 'Omar' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Continue reading' })).toBeInTheDocument();
    expect(screen.queryByText(/welcome/i)).not.toBeInTheDocument();
  });

  it('a card opens the reader at the saved unit; a finished chapter opens the next one', async () => {
    mockApi(routes());
    mount('en');
    const first = (await screen.findAllByRole('link', { name: /ون بيس/ }))[0] as HTMLElement;
    expect(first).toHaveAttribute('href', '/read/u-op-1089');
    // the chapter is said once, by the button
    expect(screen.getAllByText(/Ch\. 1089/)).toHaveLength(1);
    const second = screen.getAllByRole('link', { name: /Solo Leveling/ })[0] as HTMLElement;
    expect(second).toHaveAttribute('href', '/read/u-sl-180');
    expect(within(second).getByText('Next: Ch. 180')).toBeInTheDocument();
  });

  it('the first item leads: one primary button opens the reader at the saved unit', async () => {
    mockApi(routes());
    renderWithProviders(<HomeScreen />, {
      route: '/',
      path: '/',
      language: 'en',
      session: sessionFor(member),
      routes: [{ path: '/read/:id', element: <p>reader reached</p> }],
    });
    const cta = await screen.findByRole('button', { name: 'Continue: Ch. 1089' });
    expect(screen.getAllByRole('button', { name: /^Continue/ })).toHaveLength(1);
    expect(screen.getByText('42% read', { selector: 'bdi' })).toBeInTheDocument();
    await userEvent.click(cta);
    expect(await screen.findByText('reader reached')).toBeInTheDocument();
  });

  it('says the same in Arabic and offers the next chapter for a finished lead', async () => {
    mockApi([
      { method: 'GET', path: '/api/progress/continue', body: { items: [continueItems[1]] } },
      ...routes(),
    ]);
    mount('ar');
    expect(await screen.findByRole('button', { name: 'ابدأ الفصل التالي' })).toBeInTheDocument();
  });

  it('a work in two rows names only the tapped row’s cover os-cover (B1)', async () => {
    mockApi(routes());
    const { container } = mount('en');
    await screen.findByRole('heading', { name: 'Recently on your shelf' });
    const recent = (await screen.findAllByRole('link', { name: /ون بيس/ })).find((a) =>
      a.getAttribute('href')?.startsWith('/works/'),
    ) as HTMLElement;
    // the tile names its cover on the click that opens it; stay on the page to look
    const stay = (event: Event) => event.preventDefault();
    document.addEventListener('click', stay, { capture: true });
    await userEvent.click(recent);
    document.removeEventListener('click', stay, { capture: true });
    const named = Array.from(container.querySelectorAll<HTMLElement>('*')).filter(
      (el) => el.style.viewTransitionName === 'os-cover',
    );
    expect(named).toHaveLength(1);
    expect(recent.contains(named[0] as HTMLElement)).toBe(true);
  });

  it('the first item is the page’s stage: name, book, one button; the others stand in the row below (B2)', async () => {
    mockApi(routes());
    const { container } = mount('en');
    const cta = await screen.findByRole('button', { name: 'Continue: Ch. 1089' });
    const stage = cta.closest('.os-stage') as HTMLElement;
    expect(within(stage).getByRole('heading', { level: 1, name: 'Omar' })).toBeInTheDocument();
    expect(within(stage).getByRole('heading', { level: 2, name: 'ون بيس' })).toBeInTheDocument();
    // the reading line runs along the stage's foot, with the ribbon
    const line = within(stage.parentElement as HTMLElement).getByRole('progressbar');
    expect(line).toHaveAttribute('aria-valuenow', '42');
    expect(line.previousElementSibling).toBe(stage);
    expect(container.querySelectorAll('.os-stage')).toHaveLength(1);
    const row = screen.getByRole('region', { name: 'Continue reading' });
    expect(stage.contains(row)).toBe(false);
    expect(within(row).getByRole('link', { name: /Solo Leveling/ })).toBeInTheDocument();
    expect(within(row).queryByRole('link', { name: /ون بيس/ })).not.toBeInTheDocument();
  });

  it('with nothing in progress the stage shows the picks, stepped by hand; with none there is no stage', async () => {
    vi.stubGlobal('Image', FakeImage);
    mockApi([
      { method: 'GET', path: '/api/progress/continue', body: { items: [] } },
      ...routes([{ method: 'GET', path: '/api/sources/3asq/latest', body: latestPage() }], withLatest),
    ]);
    const { container } = mount('en');
    expect(await screen.findByRole('heading', { level: 3, name: 'ون بيس' })).toBeInTheDocument();
    const stage = container.querySelector('.os-stage') as HTMLElement;
    expect(within(stage).getByRole('button', { name: 'Open its page' })).toBeInTheDocument();
    // the list is not a label over the title: it is named beside the counter, and by the hidden heading
    expect(within(stage).getByRole('heading', { level: 2, name: 'Picks from your sites' })).toHaveClass(
      'sr-only',
    );
    const named = within(stage).getByText('Picks from your sites', { selector: 'span' });
    expect(named.parentElement).toContainElement(within(stage).getByRole('button', { name: 'Next book' }));
    await userEvent.click(within(stage).getByRole('button', { name: 'Next book' }));
    expect(screen.getByRole('heading', { level: 3, name: 'قاتل الشياطين' })).toBeInTheDocument();
    await userEvent.click(within(stage).getByRole('button', { name: 'Previous book' }));
    expect(screen.getByRole('heading', { level: 3, name: 'ون بيس' })).toBeInTheDocument();
    expect(
      screen.getByText('Nothing in progress yet. Find a work and open its first chapter.'),
    ).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it('a book whose chapter line repeats the work title hides it (B2)', async () => {
    const book = {
      ...(continueItems[2] as object),
      work: { ...(continueItems[2] as { work: object }).work, title: 'الأيام' },
      unit: { id: 'u-ay-1', track_id: 't-ay', title: 'الأيام', number: null },
    };
    mockApi([{ method: 'GET', path: '/api/progress/continue', body: { items: [book] } }, ...routes()]);
    const { container } = mount('ar');
    await screen.findByRole('button', { name: 'تابع' });
    const lead = container.querySelector('[data-lead-text]') as HTMLElement;
    expect(within(lead).getAllByText('الأيام')).toHaveLength(1);
  });

  it('a Continue tile spaces its chapter from the percent and drops a chapter that repeats the title', async () => {
    const book = {
      ...(continueItems[2] as object),
      work: { ...(continueItems[2] as { work: object }).work, title: 'الأيام' },
      unit: { id: 'u-ay-1', track_id: 't-ay', title: 'الأيام', number: null },
    };
    mockApi([
      {
        method: 'GET',
        path: '/api/progress/continue',
        body: { items: [continueItems[1], continueItems[0], book] },
      },
      ...routes(),
    ]);
    const { container } = mount('en');
    await screen.findAllByText('ون بيس');
    const captions = [...container.querySelectorAll('li .text-caption')].map((c) => c.textContent);
    expect(captions).toContain('Ch. 1089 42%');
    expect(captions).toContain('18%');
  });

  it('Home meta carries no middle dot (B2)', async () => {
    mockApi(routes());
    const { container } = mount('en');
    await screen.findByRole('button', { name: 'Continue: Ch. 1089' });
    expect(container.textContent).not.toContain('·');
  });

  it('section headers carry no counts', async () => {
    mockApi(routes());
    mount('en');
    await screen.findByRole('link', { name: /Vagabond/ });
    for (const name of ['Continue reading', 'Recently on your shelf']) {
      const head = screen.getByRole('heading', { name }).parentElement as HTMLElement;
      expect(head.textContent).not.toMatch(/\d/);
    }
  });

  it('warms exactly one unit: the first card’s target', async () => {
    const api = mockApi(routes());
    mount('en');
    await screen.findAllByRole('link', { name: /ون بيس/ });
    await vi.waitFor(() =>
      expect(api.calls.filter((c) => c.path.startsWith('/api/reader/units/'))).toHaveLength(1),
    );
    expect(api.calls.find((c) => c.path.startsWith('/api/reader/units/'))?.path).toBe(
      '/api/reader/units/u-op-1089',
    );
  });

  it('lists the shelf’s twelve most recent works, then Open shelf', async () => {
    const api = mockApi(routes());
    mount('en');
    expect(await screen.findByRole('heading', { name: 'Recently on your shelf' })).toBeInTheDocument();
    const call = api.calls.find((c) => c.path === '/api/shelf');
    expect(call?.url.searchParams.get('sort')).toBe('recent');
    expect(await screen.findByRole('link', { name: /Vagabond/ })).toHaveAttribute('href', '/works/w-vg');
    expect(screen.getByRole('link', { name: 'Open shelf' })).toHaveAttribute('href', '/shelf');
  });

  it('shows the empty state with a Search action', async () => {
    mockApi([
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'GET', path: '/api/me/settings', body: settingsBody({ discover_sources: null }) },
      { method: 'GET', path: '/api/progress/continue', body: { items: [] } },
      { method: 'GET', path: '/api/shelf', body: { items: [] } },
    ]);
    mount('en');
    expect(
      await screen.findByText('Nothing in progress yet. Find a work and open its first chapter.'),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Search' }));
    expect(await screen.findByText('search reached')).toBeInTheDocument();
  });

  it('shows an error with retry, in Arabic', async () => {
    mockApi([
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'GET', path: '/api/me/settings', body: settingsBody({ discover_sources: null }) },
      { method: 'GET', path: '/api/progress/continue', status: 500, body: problem('INTERNAL', 500) },
      { method: 'GET', path: '/api/shelf', body: { items: [] } },
    ]);
    mount('ar', owner);
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'أعد المحاولة' })).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('renders and passes axe (%s)', async (language) => {
    mockApi(routes());
    const { container } = mount(language, language === 'ar' ? owner : member);
    await screen.findAllByRole('link', { name: /ون بيس/ });
    expect(await axeViolations(container)).toEqual([]);
  });

  describe('New on 3asq row (E43)', () => {
    const latest = (body: unknown = latestPage(), status = 200) => ({
      method: 'GET' as const,
      path: '/api/sources/3asq/latest',
      status,
      body,
    });

    it('shows a New on 3asq row from E43, one tile per listing, a missing cover drawn as its title', async () => {
      const api = mockApi(routes([latest()], withLatest));
      mount('en');
      expect(await screen.findByRole('heading', { name: 'New on ⁨العاشق⁩' })).toBeInTheDocument();
      const row = screen.getByRole('region', { name: 'New on ⁨العاشق⁩' });
      expect(within(row).getAllByRole('button')).toHaveLength(3);
      // a button is as wide as its content unless told otherwise: a short title without a cover shrank its tile
      for (const tile of within(row).getAllByRole('button')) expect(tile).toHaveClass('w-full');
      expect(within(row).getByRole('button', { name: /هجوم العمالقة/ })).toBeInTheDocument();
      const call = api.calls.find((c) => c.path === '/api/sources/3asq/latest');
      expect(call?.url.searchParams.get('page')).toBe('1');
    });

    it('tapping a tile resolves the listing (E22) and opens the work', async () => {
      const api = mockApi(
        routes(
          [
            latest(),
            {
              method: 'POST',
              path: '/api/works/resolve',
              body: { work_id: 'w-new', track_id: 't-new', created: true },
            },
          ],
          withLatest,
        ),
      );
      renderWithProviders(<HomeScreen />, {
        route: '/',
        path: '/',
        language: 'en',
        session: sessionFor(member),
        routes: [{ path: '/works/:id', element: <p>work reached</p> }],
      });
      await userEvent.click(await screen.findByRole('button', { name: /قاتل الشياطين/ }));
      expect(await screen.findByText('work reached')).toBeInTheDocument();
      expect(api.calls.find((c) => c.path === '/api/works/resolve')?.body).toEqual({
        source_id: '3asq',
        source_key: 'k-1',
        language: 'ar',
      });
    });

    it('has no row when the source lacks the latest capability or is off', async () => {
      const api = mockApi(
        routes(
          [],
          withLatest.map((s) =>
            s.id === '3asq' ? { ...s, enabled: false, status: 'disabled' as const } : s,
          ),
        ),
      );
      mount('en');
      await screen.findByRole('heading', { name: 'Continue reading' });
      await screen.findAllByRole('link', { name: /ون بيس/ });
      expect(screen.queryByRole('region', { name: /New on/ })).not.toBeInTheDocument();
      expect(api.calls.some((c) => c.path.endsWith('/latest'))).toBe(false);
    });

    it('asks a source again after its last request failed: "unavailable" is only what happened then', async () => {
      mockApi(
        routes(
          [latest()],
          withLatest.map((s) => (s.id === '3asq' ? { ...s, status: 'unavailable' as const } : s)),
        ),
      );
      mount('en');
      expect(await screen.findByRole('region', { name: 'New on ⁨العاشق⁩' })).toBeInTheDocument();
    });

    it('hides the row when E43 returns nothing', async () => {
      mockApi(routes([latest(latestPage([]))], withLatest));
      mount('en');
      await screen.findAllByRole('link', { name: /ون بيس/ });
      await vi.waitFor(() =>
        expect(screen.queryByRole('region', { name: /New on/ })).not.toBeInTheDocument(),
      );
      expect(screen.queryByRole('heading', { name: /New on/ })).not.toBeInTheDocument();
    });

    it('a site that fails has no row, only its name in one line whose retry asks E43 again', async () => {
      let n = 0;
      const api = mockApi(
        routes(
          [
            {
              method: 'GET',
              path: '/api/sources/3asq/latest',
              handler: () =>
                ++n === 1
                  ? { status: 502, body: problem('SOURCE_UNAVAILABLE', 502) }
                  : { status: 200, body: latestPage() },
            },
          ],
          withLatest,
        ),
      );
      mount('en');
      const line = await screen.findByRole('status');
      expect(line).toHaveTextContent('Couldn’t get what is new on');
      expect(line).toHaveTextContent('العاشق');
      expect(screen.queryByRole('region', { name: /New on/ })).not.toBeInTheDocument();
      await userEvent.click(within(line).getByRole('button', { name: 'Try again' }));
      await vi.waitFor(() =>
        expect(
          within(screen.getByRole('region', { name: 'New on ⁨العاشق⁩' })).getByRole('button', {
            name: /ون بيس/,
          }),
        ).toBeInTheDocument(),
      );
      expect(screen.queryByRole('status')).not.toBeInTheDocument();
      expect(api.calls.filter((c) => c.path === '/api/sources/3asq/latest')).toHaveLength(2);
    });

    describe('on a desktop', () => {
      beforeEach(() => {
        screenIs(true);
        vi.stubGlobal('Image', FakeImage);
      });
      afterEach(() => vi.unstubAllGlobals());

      it('opens on the stage with a new work, then Continue reading as a row without a lead', async () => {
        const api = mockApi(routes([latest()], withLatest));
        const { container } = mount('en');
        expect(await screen.findByRole('heading', { level: 3, name: 'ون بيس' })).toBeInTheDocument();
        const stage = screen.getByRole('region', { name: 'Picks from your sites' });
        // the third work of the list has no cover: not on the stage
        expect(within(stage).getByText('1 of 2')).toBeInTheDocument();
        const cont = await screen.findByRole('region', { name: 'Continue reading' });
        expect(stage.compareDocumentPosition(cont) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
        expect(container.querySelector('[data-lead]')).toBeNull();
        const first = (await within(cont).findAllByRole('link'))[0] as HTMLElement;
        expect(first).toHaveAttribute('href', '/read/u-op-1089');
        expect(first).toHaveTextContent('Ch. 1089 42%');
        // the stage and the row below share one request
        expect(api.calls.filter((c) => c.path === '/api/sources/3asq/latest')).toHaveLength(1);
      });

      it('starts with five sites’ rows, and a button opens the others', async () => {
        const base = withLatest.find((s) => s.id === '3asq') as (typeof sources)[number];
        const many = Array.from({ length: 8 }, (_, i) => ({ ...base, id: `s${i}`, name: `Site ${i}` }));
        const lists = many.map((s) => ({
          method: 'GET',
          path: `/api/sources/${s.id}/latest`,
          body: { ...latestPage(['ون بيس']), source_id: s.id },
        }));
        mockApi(routes(lists, many));
        mount('en');
        const siteRows = () => screen.queryAllByRole('region', { name: /^New on .*Site/ });
        await waitFor(() => expect(siteRows()).toHaveLength(5));
        await userEvent.click(screen.getByRole('button', { name: 'New on your other sites (3)' }));
        await waitFor(() => expect(siteRows()).toHaveLength(8));
        expect(screen.queryByRole('button', { name: /other sites/ })).toBeNull();
      });

      it('an author is cut at the end of the name, in either language', async () => {
        mockApi(routes());
        mount('ar', owner);
        const row = await screen.findByRole('region', { name: 'أُضيف حديثًا إلى رفّك' });
        const creator = shelfItems.find((item) => item.work.creator)?.work.creator as string;
        expect((await within(row).findAllByText(creator))[0]).toHaveAttribute('dir', 'auto');
      });

      it('has no stage when no site lists new works', async () => {
        mockApi(routes());
        const { container } = mount('en');
        await screen.findByRole('region', { name: 'Continue reading' });
        await vi.waitFor(() => expect(container.querySelector('.os-stage')).toBeNull());
      });

      it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
        mockApi(routes([latest()], withLatest));
        const { container } = mount(language, language === 'ar' ? owner : member);
        await screen.findByRole('heading', { level: 3, name: 'ون بيس' });
        expect(await axeViolations(container)).toEqual([]);
      });
    });

    it('limits the row to LATEST_ROW_LIMIT tiles', async () => {
      const many = Array.from({ length: 30 }, (_, i) => `عمل ${i + 1}`);
      mockApi(routes([latest(latestPage(many))], withLatest));
      mount('en');
      const row = await screen.findByRole('region', { name: 'New on ⁨العاشق⁩' });
      await within(row).findAllByRole('button');
      expect(within(row).getAllByRole('button')).toHaveLength(20);
    });

    // the books seen in a real browser at that width (whole or cut)
    it.each([
      [390, false, 4],
      [640, false, 4],
      [768, false, 5],
      [1023, false, 7],
      [1024, true, 5],
      [1440, true, 7],
      [1536, true, 8],
      [2560, true, 8],
    ])(
      '%i px (desktop layout: %s): the %i covers in sight come at once, the rest when the page is idle',
      async (width, desktop, covers) => {
        const idle: (() => void)[] = [];
        vi.stubGlobal('requestIdleCallback', (go: () => void) => idle.push(go));
        vi.stubGlobal('cancelIdleCallback', () => {});
        vi.stubGlobal('innerWidth', width);
        screenIs(desktop);
        const page = latestPage(Array.from({ length: 21 }, (_, i) => `عمل ${i + 1}`));
        mockApi(routes([latest(page)], withLatest));
        const { unmount } = mount('en');
        const row = await screen.findByRole('region', { name: 'New on ⁨العاشق⁩' });
        await within(row).findAllByRole('button');
        expect(row.querySelectorAll('img')).toHaveLength(covers);
        act(() => idle.at(-1)?.());
        expect(row.querySelectorAll('img')).toHaveLength(20);
        unmount();
        vi.unstubAllGlobals();
      },
    );

    it.each(['ar', 'en'] as const)('passes axe with the row (%s)', async (language) => {
      mockApi(routes([latest()], withLatest));
      const { container } = mount(language, language === 'ar' ? owner : member);
      await screen.findByRole('button', { name: /ون بيس/ });
      expect(await axeViolations(container)).toEqual([]);
    });
  });

  it('badges followed works with one summary request', async () => {
    const api = mockApi(
      routes([
        {
          method: 'GET',
          path: '/api/follows/summary',
          body: { unread: 2, works: [{ work_id: shelfItems[0]?.work.id, new_units: 2 }] },
        },
      ]),
    );
    mount();
    expect((await screen.findAllByText('2 new chapters')).length).toBeGreaterThan(0);
    expect(api.calls.filter((c) => c.path === '/api/follows/summary')).toHaveLength(1);
  });
  describe('Discover sources', () => {
    const both = sources.map((s) =>
      s.id === '3asq' || s.id === 'mangadex'
        ? { ...s, capabilities: [...s.capabilities, 'latest' as const] }
        : s,
    );
    const latestFor = (id: string) => ({
      method: 'GET' as const,
      path: `/api/sources/${id}/latest`,
      body: { ...latestPage(), source_id: id },
    });
    const withChoice = (discover_sources: string[] | null) => [
      { method: 'GET' as const, path: '/api/me/settings', body: settingsBody({ discover_sources }) },
      latestFor('3asq'),
      latestFor('mangadex'),
    ];

    it('null shows a row for every source with latest', async () => {
      mockApi([...withChoice(null), ...routes([], both)]);
      mount('en');
      expect(await screen.findByRole('region', { name: 'New on ⁨العاشق⁩' })).toBeInTheDocument();
      expect(await screen.findByRole('region', { name: /New on .*MangaDex/ })).toBeInTheDocument();
    });

    it('rows follow the chosen sources, in the chosen order, and no others', async () => {
      const api = mockApi([...withChoice(['mangadex']), ...routes([], both)]);
      mount('en');
      expect(await screen.findByRole('region', { name: /New on .*MangaDex/ })).toBeInTheDocument();
      expect(screen.queryByRole('region', { name: 'New on ⁨العاشق⁩' })).not.toBeInTheDocument();
      expect(api.calls.some((c) => c.path === '/api/sources/3asq/latest')).toBe(false);
    });

    it('keeps the chosen order', async () => {
      mockApi([...withChoice(['mangadex', '3asq']), ...routes([], both)]);
      mount('en');
      await screen.findByRole('region', { name: 'New on ⁨العاشق⁩' });
      const names = screen.getAllByRole('heading', { name: /^New on/ }).map((h) => h.textContent);
      expect(names.map((n) => n?.replace(/[\u2066-\u2069]/g, ''))).toEqual([
        'New on MangaDex',
        'New on العاشق',
      ]);
    });

    it('links to Discover, and each row to its own source there', async () => {
      mockApi([...withChoice(['3asq']), ...routes([], both)]);
      mount('en');
      expect(await screen.findByRole('link', { name: 'Discover more' })).toHaveAttribute('href', '/discover');
      const row = await screen.findByRole('region', { name: 'New on ⁨العاشق⁩' });
      expect(within(row).getByRole('link', { name: /See all new on/ })).toHaveAttribute(
        'href',
        '/discover?source=3asq',
      );
    });
  });
});
