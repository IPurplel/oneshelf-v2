import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ProfileSettings, SourceInfo } from '../../api/types';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { settingsBody } from '../settings/settings.fixtures';
import { sources as baseSources, listing } from '../shelf/testdata';
import DiscoverScreen from './DiscoverScreen';

const withLatest = (ids: string[]): SourceInfo[] =>
  baseSources.map((s) => (ids.includes(s.id) ? { ...s, capabilities: [...s.capabilities, 'latest'] } : s));
const sources = withLatest(['3asq', 'mangadex']);

const settings = (discover_sources: string[] | null): ProfileSettings => settingsBody({ discover_sources });

const page = (sourceId: string, n: number, titles: string[], next: number | null) => ({
  source_id: sourceId,
  query: '',
  page: n,
  items: titles.map((title, i) =>
    listing({ source_id: sourceId, source_key: `${sourceId}-${n}-${i}`, title, languages: ['ar'] }),
  ),
  next_page: next,
  resolved_from_url: false,
  hidden_by_filter: 0,
});

const routesFor = (discover: string[] | null, extra: object[] = [], list = sources) => [
  { method: 'GET' as const, path: '/api/sources', body: { items: list } },
  { method: 'GET' as const, path: '/api/me/settings', body: settings(discover) },
  ...(extra as never[]),
];
/** E43 for one page of one source; other pages answer 404 so a wrong page number fails loudly. */
const latest = (id: string, p: number, body: unknown) => ({
  method: 'GET' as const,
  path: `/api/sources/${id}/latest`,
  handler: ({ url }: { url: URL }) =>
    Number(url.searchParams.get('page')) === p ? { body } : { status: 404, body: problem('NOT_FOUND', 404) },
});

/** A book of the open site that the stage holds. */
const onStage = (name: string) => screen.findByRole('heading', { level: 3, name });
const touchScreen = () =>
  vi
    .spyOn(window, 'matchMedia')
    .mockImplementation(
      (query: string) =>
        ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as never,
    );
const many = Array.from({ length: 9 }, (_, i) => `Book ${i + 1}`);

const mount = (route = '/discover', language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<DiscoverScreen />, {
    route,
    path: '/discover',
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    routes: [{ path: '/works/:id', element: <p>work reached</p> }],
  });

describe('DiscoverScreen', () => {
  it('on a phone the newest book has a stage with the title and the sites; the grid goes on from the second', async () => {
    touchScreen();
    const api = mockApi(routesFor(null, [latest('3asq', 1, page('3asq', 1, many, null))]));
    mount();
    expect(await onStage('Book 1')).toBeInTheDocument();
    const stage = screen.getByRole('region', { name: /New on/ });
    expect(within(stage).getByRole('heading', { level: 1, name: 'Discover' })).toBeInTheDocument();
    expect(within(stage).getByRole('group', { name: 'Site' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^Book/ })).toHaveLength(8);
    expect(screen.queryByRole('button', { name: /^Book 1$/ })).not.toBeInTheDocument();
    expect(api.calls.filter((c) => c.path === '/api/sources/3asq/latest')).toHaveLength(1);
  });

  it('on a wide desktop the stage holds six and the grid the rest: no book twice, none lost', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query: string) =>
        ({ matches: true, media: query, addEventListener() {}, removeEventListener() {} }) as never,
    );
    mockApi(routesFor(null, [latest('3asq', 1, page('3asq', 1, many, null))]));
    mount();
    await onStage('Book 1');
    const stage = screen.getByRole('region', { name: /New on/ });
    expect(within(stage).getByText('1 of 6')).toBeInTheDocument();
    expect(within(stage).getAllByRole('button', { name: /^Show/ })).toHaveLength(5);
    // a tile is named by its title; the stage's queue by "Show …"
    for (const name of ['Book 7', 'Book 8', 'Book 9'])
      expect(screen.getByRole('button', { name: new RegExp(`^${name}`) })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^Book/ })).toHaveLength(3);
    expect(screen.queryByRole('button', { name: /^Book 6$/ })).not.toBeInTheDocument();
  });

  it('on a desktop the open site has the stage, with the title and the sites on it; another site changes it', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query: string) =>
        ({
          matches: query.includes('1024px'),
          media: query,
          addEventListener() {},
          removeEventListener() {},
        }) as never,
    );
    const api = mockApi(
      routesFor(null, [
        latest('3asq', 1, page('3asq', 1, ['ون بيس'], null)),
        latest('mangadex', 1, page('mangadex', 1, ['Frieren'], null)),
      ]),
    );
    mount();
    expect(await screen.findByRole('heading', { level: 3, name: 'ون بيس' })).toBeInTheDocument();
    const stage = screen.getByRole('region', { name: /New on/ });
    expect(within(stage).getByRole('heading', { level: 1, name: 'Discover' })).toBeInTheDocument();
    expect(screen.getAllByRole('group', { name: 'Site' })).toHaveLength(1);
    expect(api.calls.filter((c) => c.path === '/api/sources/3asq/latest')).toHaveLength(1);
    await userEvent.click(within(stage).getByRole('button', { name: 'MangaDex' }));
    expect(await screen.findByRole('heading', { level: 3, name: 'Frieren' })).toBeInTheDocument();
  });

  it('null shows every source with latest as a chip, the first one active', async () => {
    mockApi(routesFor(null, [latest('3asq', 1, page('3asq', 1, ['ون بيس'], null))]));
    mount();
    const group = await screen.findByRole('group', { name: 'Site' });
    // one row that scrolls on touch and on a desktop, however many sites; a narrow window with a mouse has no arrows: wraps
    expect(group.lastElementChild).toHaveClass('overflow-x-auto', 'sm:max-lg:pointer-fine:flex-wrap');
    const chips = within(group).getAllByRole('button');
    expect(chips.map((c) => c.textContent)).toEqual(['العاشق', 'MangaDex']);
    expect(chips[0]).toHaveAttribute('aria-pressed', 'true');
    expect(chips[1]).toHaveAttribute('aria-pressed', 'false');
    expect(await onStage('ون بيس')).toBeInTheDocument();
  });

  it('keeps the chosen order and ignores ids that cannot be shown', async () => {
    mockApi(
      routesFor(
        ['mangadex', 'gone', '3asq'],
        [latest('mangadex', 1, page('mangadex', 1, ['Vagabond'], null))],
      ),
    );
    mount();
    const group = await screen.findByRole('group', { name: 'Site' });
    expect(
      within(group)
        .getAllByRole('button')
        .map((c) => c.textContent),
    ).toEqual(['MangaDex', 'العاشق']);
    expect(await onStage('Vagabond')).toBeInTheDocument();
  });

  it('?source= picks the active chip; clicking another updates the URL and the list', async () => {
    mockApi(
      routesFor(null, [
        latest('3asq', 1, page('3asq', 1, ['ون بيس'], null)),
        latest('mangadex', 1, page('mangadex', 1, ['Vagabond'], null)),
      ]),
    );
    const { router } = mount('/discover?source=mangadex');
    expect(await onStage('Vagabond')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'العاشق' }));
    expect(await onStage('ون بيس')).toBeInTheDocument();
    expect(router.state.location.search).toBe('?source=3asq');
    expect(screen.queryByRole('heading', { name: 'Vagabond' })).not.toBeInTheDocument();
  });

  it('load more fetches page 2 and the button goes away when next_page is null', async () => {
    const api = mockApi(
      routesFor(
        ['3asq'],
        [
          latest('3asq', 1, page('3asq', 1, ['ون بيس'], 2)),
          // the same path again for page 2: the first matching route answers, so one handler serves both pages
        ].map((r) => ({
          ...r,
          handler: ({ url }: { url: URL }) => ({
            body:
              url.searchParams.get('page') === '2'
                ? page('3asq', 2, ['بليتش'], null)
                : page('3asq', 1, ['ون بيس'], 2),
          }),
        })),
      ),
    );
    mount();
    await onStage('ون بيس');
    await userEvent.click(screen.getByRole('button', { name: 'Load more' }));
    expect(await screen.findByRole('button', { name: /بليتش/ })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 3, name: 'ون بيس' })).toBeInTheDocument();
    expect(
      api.calls
        .filter((c) => c.path === '/api/sources/3asq/latest')
        .map((c) => c.url.searchParams.get('page')),
    ).toEqual(['1', '2']);
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument();
  });

  it('a failed list shows an error with retry, never an empty list', async () => {
    let fail = true;
    mockApi(
      routesFor(
        ['3asq'],
        [
          {
            method: 'GET',
            path: '/api/sources/3asq/latest',
            handler: () =>
              fail
                ? { status: 500, body: problem('INTERNAL', 500) }
                : { body: page('3asq', 1, ['ون بيس'], null) },
          },
        ],
      ),
    );
    mount();
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.queryByText('Nothing new on this site right now.')).not.toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await onStage('ون بيس')).toBeInTheDocument();
  });

  it('an empty list says so', async () => {
    mockApi(routesFor(['3asq'], [latest('3asq', 1, page('3asq', 1, [], null))]));
    mount();
    expect(await screen.findByText('Nothing new on this site right now.')).toBeInTheDocument();
  });

  it('opening a tile resolves the listing and goes to the work', async () => {
    const api = mockApi(
      routesFor(
        ['3asq'],
        [
          latest('3asq', 1, page('3asq', 1, ['ون بيس'], null)),
          { method: 'POST', path: '/api/works/resolve', body: { work_id: 'w-op' } },
        ],
      ),
    );
    mount();
    await onStage('ون بيس');
    await userEvent.click(screen.getByRole('button', { name: 'Open its page' }));
    expect(await screen.findByText('work reached')).toBeInTheDocument();
    expect(api.calls.find((c) => c.path === '/api/works/resolve')?.body).toEqual({
      source_id: '3asq',
      source_key: '3asq-1-0',
      language: 'ar',
    });
  });

  it('with no chosen sites, an empty state opens the checklist', async () => {
    mockApi(routesFor([]));
    mount();
    expect(await screen.findByText('You haven’t chosen any sites for Discover.')).toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Site' })).not.toBeInTheDocument();
    const buttons = screen.getAllByRole('button', { name: 'Choose sites' });
    await userEvent.click(buttons[buttons.length - 1] as HTMLElement);
    expect(await screen.findByRole('dialog', { name: 'Choose sites' })).toBeInTheDocument();
  });

  it('saving the checklist sends the ticked sites in tick order', async () => {
    const api = mockApi(
      routesFor(
        ['3asq'],
        [
          latest('3asq', 1, page('3asq', 1, ['ون بيس'], null)),
          { method: 'PATCH', path: '/api/me/settings', body: settings(['3asq', 'mangadex']) },
        ],
      ),
    );
    mount();
    await onStage('ون بيس');
    await userEvent.click(screen.getByRole('button', { name: 'Choose sites' }));
    const dialog = await screen.findByRole('dialog', { name: 'Choose sites' });
    expect(within(dialog).getByRole('checkbox', { name: 'العاشق' })).toBeChecked();
    expect(within(dialog).queryByRole('checkbox', { name: 'نور بوك' })).not.toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('checkbox', { name: 'MangaDex' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({
        discover_sources: ['3asq', 'mangadex'],
      }),
    );
  });

  it('saving leaves out a saved site that is no longer offered', async () => {
    const api = mockApi(
      routesFor(
        ['gone', '3asq'],
        [
          latest('3asq', 1, page('3asq', 1, ['ون بيس'], null)),
          { method: 'PATCH', path: '/api/me/settings', body: settings(['3asq']) },
        ],
      ),
    );
    mount();
    await onStage('ون بيس');
    await userEvent.click(screen.getByRole('button', { name: 'Choose sites' }));
    const dialog = await screen.findByRole('dialog', { name: 'Choose sites' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ discover_sources: ['3asq'] }),
    );
  });

  it('“Use all sites” saves null', async () => {
    const api = mockApi(
      routesFor(
        ['3asq'],
        [
          latest('3asq', 1, page('3asq', 1, ['ون بيس'], null)),
          { method: 'PATCH', path: '/api/me/settings', body: settings(null) },
        ],
      ),
    );
    mount();
    await onStage('ون بيس');
    await userEvent.click(screen.getByRole('button', { name: 'Choose sites' }));
    const dialog = await screen.findByRole('dialog', { name: 'Choose sites' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Use all sites' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ discover_sources: null }),
    );
  });

  it.each(['ar', 'en'] as const)('renders and passes axe (%s)', async (language) => {
    mockApi(routesFor(null, [latest('3asq', 1, page('3asq', 1, ['ون بيس'], 2))]));
    const { container } = mount('/discover', language);
    await onStage('ون بيس');
    expect(await axeViolations(container)).toEqual([]);
  });
});
