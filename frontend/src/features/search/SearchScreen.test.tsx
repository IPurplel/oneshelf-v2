import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ProfileSettings } from '../../api/types';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { listing, sources } from '../shelf/testdata';

const noSearchSource = {
  ...sources[0],
  id: 'webtoon',
  name: 'WEBTOON',
  languages: ['en'],
  capabilities: ['work', 'catalog'] as const,
  homepage_url: 'https://www.webtoons.com',
  attribution: 'WEBTOON',
  access_levels: ['link', 'catalog'] as const,
};
const withWebtoon = [...sources, noSearchSource] as typeof sources;

import SearchScreen from './SearchScreen';

const settings = (langs: string[]): ProfileSettings => ({
  content_languages: langs,
  reader_pages: { mode: 'paged', direction: 'auto', fit: 'width', spread: 'auto' },
  reader_book: { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6, measure: 'normal' },
  auto_download: { next_units: 0 },
  discover_sources: null,
  content_filter: { mangadex: ['safe', 'suggestive'] },
});
const page = (source_id: string, items: ReturnType<typeof listing>[], extra = {}) => ({
  source_id,
  query: 'x',
  page: 1,
  items,
  next_page: null,
  resolved_from_url: false,
  hidden_by_filter: 0,
  ...extra,
});
const search = (id: string, body: unknown, status = 200) => ({
  method: 'GET' as const,
  path: `/api/sources/${id}/search`,
  status,
  body,
});
const base = (langs = ['ar', 'en'], srcs = sources) => [
  { method: 'GET' as const, path: '/api/sources', body: { items: srcs } },
  { method: 'GET' as const, path: '/api/me/settings', body: settings(langs) },
];
const mount = (route: string, language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<SearchScreen />, {
    route,
    path: '/search',
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    routes: [{ path: '/works/:id', element: <p>work reached</p> }],
  });
const searchCalls = (api: { calls: { path: string }[] }) =>
  api.calls.filter((c) => /^\/api\/sources\/[^/]+\/search$/.test(c.path)).map((c) => c.path.split('/')[3]);

describe('SearchScreen', () => {
  it('shows the hint and sends nothing before a query', async () => {
    const api = mockApi(base());
    mount('/search');
    expect(await screen.findByText(/Search every source at once/)).toBeInTheDocument();
    expect(searchCalls(api)).toEqual([]);
  });

  it('does not search while typing, only on submit, and puts the query in the URL', async () => {
    const api = mockApi([
      ...base(),
      search('3asq', page('3asq', [])),
      search('mangadex', page('mangadex', [])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
    ]);
    const view = mount('/search');
    await screen.findByText(/Search every source/);
    await userEvent.type(screen.getByLabelText('Search'), 'vagabond');
    expect(searchCalls(api)).toEqual([]);
    await userEvent.keyboard('{Enter}');
    await vi.waitFor(() => expect(searchCalls(api)).toHaveLength(4));
    expect(view.router.state.location.search).toBe('?q=vagabond');
  });

  it.each([
    [
      ['ar', 'en'],
      ['العاشق', 'MangaDex', 'نور بوك', 'Project Gutenberg'],
    ],
    [['en'], ['MangaDex', 'Project Gutenberg', 'العاشق', 'نور بوك']],
  ])('orders sources for content languages %j', async (langs, order) => {
    mockApi([
      ...base(langs),
      ...['3asq', 'mangadex', 'noorbook', 'gutenberg'].map((id) => search(id, page(id, [listing()]))),
    ]);
    mount('/search?q=x');
    await screen.findAllByRole('heading', { level: 2 });
    const headings = (await screen.findAllByRole('heading', { level: 2 })).map((h) => h.textContent);
    expect(headings).toEqual(order);
  });

  it('Arabic words put the Arabic sources first, whatever the profile reads first', async () => {
    mockApi([
      ...base(['en', 'ar']),
      ...['3asq', 'mangadex', 'noorbook', 'gutenberg'].map((id) => search(id, page(id, [listing()]))),
    ]);
    mount(`/search?q=${encodeURIComponent('ون بيس')}`);
    const headings = (await screen.findAllByRole('heading', { level: 2 })).map((h) => h.textContent);
    expect(headings).toEqual(['العاشق', 'MangaDex', 'نور بوك', 'Project Gutenberg']);
  });

  it('sources with no results share one line instead of a block each', async () => {
    mockApi([
      ...base(['en']),
      search('mangadex', page('mangadex', [listing()])),
      ...['3asq', 'noorbook', 'gutenberg'].map((id) => search(id, page(id, []))),
    ]);
    mount('/search?q=x');
    const line = await screen.findByText(/No results for “x” in .*Project Gutenberg.*العاشق.*نور بوك/);
    expect(line).not.toHaveTextContent('Try a shorter word');
    await vi.waitFor(() => expect(screen.getAllByRole('heading', { level: 2 })).toHaveLength(1));
  });

  it('when no source finds anything, the line also says what to try', async () => {
    mockApi([
      ...base(['en']),
      ...['3asq', 'mangadex', 'noorbook', 'gutenberg'].map((id) => search(id, page(id, []))),
    ]);
    mount('/search?q=x');
    expect(await screen.findByText(/Try a shorter word/)).toBeInTheDocument();
    // more than three names would be a wall of text: a count that opens to the names
    await userEvent.click(screen.getByText('No results for “x” in 4 sources.'));
    expect(screen.getByText(/MangaDex.*Project Gutenberg/)).toBeVisible();
    expect(screen.queryByRole('heading', { level: 2 })).not.toBeInTheDocument();
  });

  it('sends lang once per content language, repeated', async () => {
    const api = mockApi([
      ...base(['ar', 'en']),
      search('mangadex', page('mangadex', [])),
      search('3asq', page('3asq', [])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
    ]);
    mount('/search?q=x');
    await vi.waitFor(() => expect(searchCalls(api)).toHaveLength(4));
    const md = api.calls.find((c) => c.path === '/api/sources/mangadex/search');
    expect(md?.url.searchParams.getAll('lang')).toEqual(['ar', 'en']);
    expect(md?.url.searchParams.get('page')).toBe('1');
  });

  it('one failing source shows its error while the others show results', async () => {
    mockApi([
      ...base(),
      search('3asq', problem('SOURCE_UNAVAILABLE', 503), 503),
      search('mangadex', page('mangadex', [listing()])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
    ]);
    mount('/search?q=vagabond');
    expect((await screen.findAllByRole('button', { name: /Vagabond/ }))[0]).toBeInTheDocument();
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent("Couldn't reach ⁨العاشق⁩ right now");
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('a slow source does not delay the others', async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => {
      release = r;
    });
    const api = mockApi([
      ...base(),
      { ...search('3asq', page('3asq', [])), wait: gate },
      search('mangadex', page('mangadex', [listing()])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
    ]);
    mount('/search?q=vagabond');
    expect((await screen.findAllByRole('button', { name: /Vagabond/ }))[0]).toBeInTheDocument();
    expect(screen.queryByText(/No results for “vagabond” in .*العاشق/)).not.toBeInTheDocument();
    await act(async () => release());
    expect(await screen.findByText(/No results for “vagabond” in .*العاشق/)).toBeInTheDocument();
    // every source travels over one connection (E100), so a slow site never holds one of the browser's six
    expect(api.calls.filter((c) => c.path === '/api/search')).toHaveLength(1);
  });

  it('names the source whose catalogue is being prepared and retries by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let n = 0;
      const api = mockApi([
        ...base(['en']),
        search('mangadex', page('mangadex', [])),
        search('3asq', page('3asq', [])),
        search('noorbook', page('noorbook', [])),
        {
          method: 'GET',
          path: '/api/sources/gutenberg/search',
          handler: () =>
            ++n === 1
              ? { status: 503, body: problem('CATALOG_BUILDING', 503, { retry_after: 20 }) }
              : {
                  status: 200,
                  body: page('gutenberg', [
                    listing({ source_id: 'gutenberg', title: 'Pride and Prejudice', creator: 'Jane Austen' }),
                  ]),
                },
        },
      ]);
      mount('/search?q=pride');
      expect(await screen.findByText(/Preparing the .*Project Gutenberg.* catalogue/)).toBeInTheDocument();
      await act(async () => {
        vi.advanceTimersByTime(21_000);
      });
      expect(await screen.findByRole('button', { name: /Pride and Prejudice/ })).toBeInTheDocument();
      expect(api.calls.filter((c) => c.path.includes('gutenberg/search'))).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it('asks a source marked unavailable again, and never shows the raw reason', async () => {
    const down = (detail: string) =>
      sources.map((s) =>
        s.id === 'noorbook' || s.id === 'mangadex'
          ? { ...s, status: 'unavailable' as const, status_detail: detail }
          : s,
      );
    // the mark is only the last request's outcome: without a new request it would never clear
    mockApi([
      ...base(['ar', 'en'], down('connect')),
      search('3asq', page('3asq', [])),
      search('mangadex', page('mangadex', [listing()])),
      search('noorbook', problem('SOURCE_UNAVAILABLE', 503), 503),
      search('gutenberg', page('gutenberg', [])),
    ]);
    mount('/search?q=vagabond');
    expect((await screen.findAllByRole('button', { name: /Vagabond/ }))[0]).toBeInTheDocument();
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent("Couldn't reach ⁨نور بوك⁩ right now");
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.queryByText('connect')).not.toBeInTheDocument();
  });

  describe('a site that can be searched by hand', () => {
    const noorUrl = 'https://www.noor-book.com/?search_for=';
    const byHand = sources.map((s) => (s.id === 'noorbook' ? { ...s, search_url: noorUrl } : s));
    const others = [
      search('3asq', page('3asq', [])),
      search('mangadex', page('mangadex', [listing()])),
      search('gutenberg', page('gutenberg', [])),
    ];
    const check = search('noorbook', problem('SOURCE_UNAVAILABLE', 503, { reason: 'visitor_check' }), 503);

    it('says it wants a person, and opens the same search in the browser instead of trying again', async () => {
      mockApi([...base(['ar', 'en'], byHand), ...others, check]);
      const q = 'الليالي البيضاء & 1';
      const { container } = mount(`/search?q=${encodeURIComponent(q)}`);
      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent('⁨نور بوك⁩ checks that its visitors are people');
      const link = within(alert).getByRole('link', { name: /Search on .*نور بوك/ });
      expect(link).toHaveAttribute('href', `${noorUrl}${encodeURIComponent(q)}`);
      expect(link).toHaveAttribute('target', '_blank');
      expect(link).toHaveAttribute('rel', 'noopener noreferrer');
      expect(within(alert).queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
      expect(alert).not.toHaveTextContent('visitor_check');
      expect(await axeViolations(container)).toEqual([]);
    });

    it('says it in Arabic', async () => {
      mockApi([...base(['ar', 'en'], byHand), ...others, check]);
      mount('/search?q=x', 'ar');
      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent('يتأكد نور بوك من أن الزائر إنسان');
      expect(within(alert).getByRole('link', { name: /ابحث في .*نور بوك/ })).toBeInTheDocument();
    });

    it('only out of reach: the server can be asked again, and the site can be opened', async () => {
      mockApi([
        ...base(['ar', 'en'], byHand),
        ...others,
        search('noorbook', problem('SOURCE_UNAVAILABLE', 503), 503),
      ]);
      mount('/search?q=x');
      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent("Couldn't reach ⁨نور بوك⁩ right now");
      expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument();
      expect(within(alert).getByRole('link', { name: /Search on/ })).toBeInTheDocument();
    });

    it('a site without such an address keeps only the retry', async () => {
      mockApi([...base(), ...others, check]);
      mount('/search?q=x');
      const alert = await screen.findByRole('alert');
      expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument();
      expect(within(alert).queryByRole('link')).not.toBeInTheDocument();
    });

    it('a pasted link that fails is not a search: no search button', async () => {
      mockApi([...base(['ar', 'en'], byHand), check]);
      mount(`/search?q=${encodeURIComponent('https://www.noor-book.com/كتاب-س-pdf')}`);
      const alert = await screen.findByRole('alert');
      expect(within(alert).queryByRole('link')).not.toBeInTheDocument();
    });
  });

  it('skips disabled sources', async () => {
    const off = sources.map((s) => (s.id === 'gutenberg' ? { ...s, enabled: false } : s));
    const api = mockApi([
      ...base(['en'], off),
      search('3asq', page('3asq', [])),
      search('mangadex', page('mangadex', [])),
      search('noorbook', page('noorbook', [])),
    ]);
    mount('/search?q=x');
    await vi.waitFor(() => expect(searchCalls(api)).toHaveLength(3));
    expect(searchCalls(api)).not.toContain('gutenberg');
  });

  it('a pasted 3asq link queries only 3asq and opens the work', async () => {
    const api = mockApi([
      ...base(),
      search(
        '3asq',
        page(
          '3asq',
          [listing({ source_id: '3asq', source_key: 'one-piece', title: 'ون بيس', languages: ['ar'] })],
          { resolved_from_url: true },
        ),
      ),
      {
        method: 'POST',
        path: '/api/works/resolve',
        status: 201,
        body: { work_id: 'w-op', track_id: 't-op', created: true },
      },
    ]);
    mount(`/search?q=${encodeURIComponent('https://3asq.org/manga/one-piece/')}`);
    await screen.findByText('work reached');
    expect(searchCalls(api)).toEqual(['3asq']);
    expect(api.calls.find((c) => c.path === '/api/works/resolve')?.body).toEqual({
      source_id: '3asq',
      source_key: 'one-piece',
      language: 'ar',
    });
  });

  it('a pasted link from an unknown site sends nothing and says so', async () => {
    const api = mockApi(base());
    mount(`/search?q=${encodeURIComponent('https://example.org/book/1')}`);
    expect(await screen.findByText(/isn't from a source OneShelf knows/)).toBeInTheDocument();
    expect(searchCalls(api)).toEqual([]);
  });

  it('says that some results are hidden by the profile content settings, only where the server hid some', async () => {
    mockApi([
      ...base(['en']),
      search('3asq', page('3asq', [])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
      search('mangadex', page('mangadex', [listing()], { hidden_by_filter: 2 })),
    ]);
    mount('/search?q=x');
    expect((await screen.findAllByRole('button', { name: /Vagabond/ }))[0]).toBeInTheDocument();
    const notes = screen.getAllByText("Some results are hidden by this profile's content settings.");
    expect(notes).toHaveLength(1);
    const section = notes[0]?.closest('section');
    expect(within(section as HTMLElement).getByRole('heading', { name: 'MangaDex' })).toBeInTheDocument();
  });

  it('shows the hidden-results note even when every result was hidden, in Arabic too', async () => {
    mockApi([
      ...base(['ar']),
      search('3asq', page('3asq', [])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
      search('mangadex', page('mangadex', [], { hidden_by_filter: 1 })),
    ]);
    mount('/search?q=x', 'ar');
    expect(await screen.findByText('بعض النتائج مخفية بإعدادات المحتوى لهذا الملف.')).toBeInTheDocument();
  });

  it('More loads the next page inside that section', async () => {
    const api = mockApi([
      ...base(['en']),
      search('3asq', page('3asq', [])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
      {
        method: 'GET',
        path: '/api/sources/mangadex/search',
        handler: ({ url }) =>
          url.searchParams.get('page') === '2'
            ? { body: page('mangadex', [listing({ source_key: 'md-2', title: 'Berserk' })], { page: 2 }) }
            : { body: page('mangadex', [listing()], { next_page: 2 }) },
      },
    ]);
    mount('/search?q=x');
    await userEvent.click(await screen.findByRole('button', { name: 'More from MangaDex' }));
    expect(await screen.findByRole('button', { name: /Berserk/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Vagabond/ })).toBeInTheDocument();
    expect(
      api.calls.filter((c) => c.path.includes('mangadex/search')).map((c) => c.url.searchParams.get('page')),
    ).toEqual(['1', '2']);
  });

  it('opens a work with one matching language directly (resolve navigates)', async () => {
    const api = mockApi([
      ...base(['en']),
      search('mangadex', page('mangadex', [listing({ languages: ['en', 'fr'] })])),
      search('3asq', page('3asq', [])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
      {
        method: 'POST',
        path: '/api/works/resolve',
        status: 201,
        body: { work_id: 'w-vg', track_id: 't', created: true },
      },
    ]);
    mount('/search?q=x');
    await userEvent.click(await screen.findByRole('button', { name: /Vagabond/ }));
    await screen.findByText('work reached');
    expect(api.calls.find((c) => c.path === '/api/works/resolve')?.body).toEqual({
      source_id: 'mangadex',
      source_key: 'md-1',
      language: 'en',
    });
  });

  it('asks for a language when several of the profile’s languages are offered', async () => {
    const api = mockApi([
      ...base(['ar', 'en']),
      search('mangadex', page('mangadex', [listing({ languages: ['en', 'ar'] })])),
      search('3asq', page('3asq', [])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
      {
        method: 'POST',
        path: '/api/works/resolve',
        status: 201,
        body: { work_id: 'w-vg', track_id: 't', created: true },
      },
    ]);
    mount('/search?q=x');
    await userEvent.click(await screen.findByRole('button', { name: /Vagabond/ }));
    const sheet = await screen.findByRole('dialog');
    const radios = within(sheet).getAllByRole('radio');
    // profile order first: Arabic, then English; first match is the default
    expect(radios[0]).toBeChecked();
    await userEvent.click(within(sheet).getByRole('radio', { name: 'English' }));
    await userEvent.click(within(sheet).getByRole('button', { name: 'Open' }));
    await screen.findByText('work reached');
    expect(api.calls.find((c) => c.path === '/api/works/resolve')?.body).toMatchObject({ language: 'en' });
  });

  it.each(['ar', 'en'] as const)('renders results in %s and passes axe', async (language) => {
    mockApi([
      ...base(['ar', 'en']),
      search(
        '3asq',
        page('3asq', [
          listing({ source_id: '3asq', title: 'ون بيس', creator: 'إييتشيرو أودا', languages: ['ar'] }),
        ]),
      ),
      search('mangadex', page('mangadex', [listing()])),
      search('noorbook', page('noorbook', [])),
      search('gutenberg', page('gutenberg', [])),
    ]);
    const { container } = mount('/search?q=x', language);
    await screen.findAllByRole('button', { name: /Vagabond/ });
    expect(await axeViolations(container)).toEqual([]);
  });

  describe('sources without search (WEBTOON, Tapas)', () => {
    const webtoonUrl = 'https://www.webtoons.com/en/fantasy/tower-of-god/list?title_no=95';

    it('a pasted URL is sent to sources without search', async () => {
      const api = mockApi([
        ...base(['en'], withWebtoon),
        search(
          'webtoon',
          page('webtoon', [listing({ source_id: 'webtoon', source_key: 'tog', title: 'Tower of God' })], {
            resolved_from_url: true,
          }),
        ),
        {
          method: 'POST',
          path: '/api/works/resolve',
          status: 201,
          body: { work_id: 'w-tog', track_id: 't-tog', created: true },
        },
      ]);
      mount(`/search?q=${encodeURIComponent(webtoonUrl)}`);
      await screen.findByText('work reached');
      expect(searchCalls(api)).toEqual(['webtoon']);
    });

    it('a text query skips sources without search and names them in one line', async () => {
      const api = mockApi([
        ...base(['en'], withWebtoon),
        search('3asq', page('3asq', [])),
        search('mangadex', page('mangadex', [])),
        search('noorbook', page('noorbook', [])),
        search('gutenberg', page('gutenberg', [])),
      ]);
      mount('/search?q=tower');
      await vi.waitFor(() => expect(searchCalls(api)).toHaveLength(4));
      expect(searchCalls(api)).not.toContain('webtoon');
      expect(screen.queryByRole('heading', { name: 'WEBTOON' })).not.toBeInTheDocument();
      expect(
        screen.getByText(/\u2068WEBTOON\u2069 has no search\. Paste a link to a work to open it\./),
      ).toBeInTheDocument();
    });

    it('two sources are named in one sentence, not a list of blocks', async () => {
      mockApi(
        base(
          ['en'],
          [
            ...withWebtoon,
            { ...(withWebtoon[withWebtoon.length - 1] as object), id: 'tapas', name: 'Tapas' } as never,
          ],
        ),
      );
      mount('/search');
      expect(
        await screen.findByText(/\u2068WEBTOON\u2069 and \u2068Tapas\u2069 have no search\./),
      ).toBeInTheDocument();
      expect(screen.queryByRole('region', { name: 'Sources without search' })).not.toBeInTheDocument();
    });

    it('the line is there before any query, and not at all when every source searches', async () => {
      mockApi(base(['en'], withWebtoon));
      const first = mount('/search');
      expect(await screen.findByText(/ha(s|ve) no search\./)).toBeInTheDocument();
      first.unmount();
      mockApi(base());
      mount('/search');
      await screen.findByText(/Search every source/);
      expect(screen.queryByText(/ha(s|ve) no search\./)).not.toBeInTheDocument();
    });

    it('is hidden while the query is a link', async () => {
      mockApi([
        ...base(['en'], withWebtoon),
        search('webtoon', page('webtoon', [], { resolved_from_url: true })),
      ]);
      mount(`/search?q=${encodeURIComponent(webtoonUrl)}`);
      await screen.findByRole('heading', { name: 'WEBTOON' });
      expect(screen.queryByText(/ha(s|ve) no search\./)).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Paste a link' })).not.toBeInTheDocument();
    });

    it('Paste a link fills the field from the clipboard and searches it', async () => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { readText: () => Promise.resolve(webtoonUrl) },
      });
      const api = mockApi([
        ...base(['en'], withWebtoon),
        search('webtoon', page('webtoon', [], { resolved_from_url: true })),
      ]);
      const view = mount('/search');
      await userEvent.click(await screen.findByRole('button', { name: 'Paste a link' }));
      await vi.waitFor(() => expect(searchCalls(api)).toEqual(['webtoon']));
      expect(new URLSearchParams(view.router.state.location.search).get('q')).toBe(webtoonUrl);
    });

    it('Paste a link falls back to focusing the field when the clipboard is not readable', async () => {
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { readText: () => Promise.reject(new Error('denied')) },
      });
      mockApi(base(['en'], withWebtoon));
      mount('/search');
      await userEvent.click(await screen.findByRole('button', { name: 'Paste a link' }));
      await vi.waitFor(() => expect(screen.getByLabelText('Search')).toHaveFocus());
    });

    it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
      mockApi(base(['en'], withWebtoon));
      const { container } = mount('/search', language);
      await screen.findByRole('button', { name: /Paste a link|الصق رابطًا/ });
      expect(await axeViolations(container)).toEqual([]);
    });
  });
});

describe('SearchScreen on a desktop and after failures', () => {
  const item = (id: string, n: number) => ({
    ...listing({ source_id: id, title: `Result ${n}` }),
    source_key: `${id}-${n}`,
  });
  const rest = [search('noorbook', page('noorbook', [])), search('gutenberg', page('gutenberg', []))];

  it('sources that did not answer go below the ones that did, and the index says so', async () => {
    mockApi([
      ...base(),
      search('3asq', problem('SOURCE_UNAVAILABLE', 503), 503),
      search('mangadex', page('mangadex', [item('mangadex', 1)])),
      ...rest,
    ]);
    mount('/search?q=x');
    await screen.findAllByText('Result 1');
    // the list of sites is behind one button now, not a column
    expect(screen.queryByRole('navigation', { name: 'Sources in this search', hidden: true })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Sites' }));
    const index = screen.getByRole('navigation', { name: 'Sources in this search', hidden: true });
    await vi.waitFor(() => {
      const links = within(index).getAllByRole('link', { hidden: true });
      expect(links.at(-1)).toHaveTextContent('No answer');
    });
    // a site's name in the list goes to its row, and the focus goes with it
    await userEvent.click(within(index).getByRole('link', { name: /MangaDex/, hidden: true }));
    await vi.waitFor(() => expect(screen.getByRole('region', { name: 'MangaDex' })).toHaveFocus());
    const headings = screen.getAllByRole('heading', { level: 2 });
    expect(headings.at(-1)).toHaveTextContent('العاشق');
  });

  it('a failed More keeps the results already shown', async () => {
    mockApi([
      ...base(),
      {
        method: 'GET',
        path: '/api/sources/mangadex/search',
        handler: ({ url }: { url: URL }) =>
          url.searchParams.get('page') === '2'
            ? { status: 503, body: problem('SOURCE_UNAVAILABLE', 503) }
            : { status: 200, body: page('mangadex', [item('mangadex', 1)], { next_page: 2 }) },
      } as never,
      search('3asq', page('3asq', [])),
      ...rest,
    ]);
    mount('/search?q=x');
    await screen.findAllByText('Result 1');
    await userEvent.click(screen.getByRole('button', { name: /More/ }));
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.getAllByText('Result 1').length).toBeGreaterThan(0);
  });
});

describe('SearchScreen: recent searches, sites, closest matches and kinds', () => {
  afterEach(() => localStorage.clear());
  const empties = (...ids: string[]) => ids.map((id) => search(id, page(id, [])));
  const hit = (id: string, title: string, extra = {}) =>
    listing({ source_id: id, source_key: `${id}-${title}`, title, ...extra });

  it('remembers searches per profile, removes one and clears all', async () => {
    mockApi([...base(['en']), ...empties('3asq', 'mangadex', 'noorbook', 'gutenberg')]);
    localStorage.setItem(`oneshelf.search.recent.${member.id}`, '["old"]');
    localStorage.setItem(`oneshelf.search.recent.${owner.id}`, '["not yours"]');
    const view = mount('/search');
    expect(await screen.findByRole('button', { name: 'old' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'not yours' })).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText('Search'), 'dune{Enter}');
    await act(() => view.router.navigate('/search'));
    expect(screen.getAllByRole('listitem')[0]).toHaveTextContent('dune');
    await userEvent.click(screen.getByRole('button', { name: 'Remove “old”' }));
    expect(screen.queryByRole('button', { name: 'old' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Search')).toHaveFocus();
    await userEvent.click(screen.getByRole('button', { name: 'Clear all' }));
    expect(screen.queryByRole('heading', { name: 'Recent searches' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Search')).toHaveFocus();
    expect(localStorage.getItem(`oneshelf.search.recent.${member.id}`)).toBe('[]');
  });

  it('lists the sites asked; those with new releases lead to Discover', async () => {
    mockApi(
      base(['en'], [
        { ...sources[0], id: 'gutenberg', name: 'Gutenberg', capabilities: ['search', 'work', 'latest'] },
        { ...sources[0], id: 'local', name: 'My files', capabilities: ['search', 'work'] },
      ] as typeof sources),
    );
    mount('/search');
    expect(await screen.findByRole('link', { name: 'Gutenberg' })).toHaveAttribute(
      'href',
      '/discover?source=gutenberg',
    );
    // the others are named behind one line
    expect(screen.getByText('We also search one more site')).toBeInTheDocument();
    expect(screen.getByText('My files').closest('details')).not.toHaveAttribute('open');
    expect(screen.queryByRole('link', { name: 'My files' })).not.toBeInTheDocument();
  });

  it('gathers the closest titles first, and only adds later ones at the end', async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => {
      release = r;
    });
    mockApi([
      ...base(['en']),
      search(
        'mangadex',
        page('mangadex', [hit('mangadex', 'Dune Messiah'), hit('mangadex', 'Dune', { cover_id: 'c1' })]),
      ),
      { ...search('gutenberg', page('gutenberg', [hit('gutenberg', 'Dune')])), wait: gate },
      ...empties('3asq', 'noorbook'),
    ]);
    mount('/search?q=dune');
    const closest = await screen.findByRole('region', { name: 'Closest to your search' });
    const titles = () =>
      within(closest)
        .getAllByRole('listitem')
        .map((li) => li.textContent);
    expect(titles()).toHaveLength(2);
    expect(titles()[0]).toMatch(/^DuneTakehiko.*MangaDex/);
    await act(async () => release());
    await vi.waitFor(() => expect(titles()).toHaveLength(3));
    expect(titles()[2]).toContain('Project Gutenberg');
  });

  it('waits for a cover for the first place, and sets the words alone when no site has one', async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => {
      release = r;
    });
    const bare = search('mangadex', page('mangadex', [hit('mangadex', 'Dune')]));
    mockApi([
      ...base(['en']),
      bare,
      {
        ...search('gutenberg', page('gutenberg', [hit('gutenberg', 'Dune', { cover_id: 'c2' })])),
        wait: gate,
      },
      ...empties('3asq', 'noorbook'),
    ]);
    const first = mount('/search?q=dune');
    await screen.findByText('MangaDex', { selector: 'h2 *, h3 *, h2, h3' });
    expect(screen.queryByRole('region', { name: 'Closest to your search' })).not.toBeInTheDocument();
    await act(async () => release());
    const lead = async () =>
      within(await screen.findByRole('region', { name: 'Closest to your search' })).getAllByRole(
        'listitem',
      )[0] as HTMLElement;
    expect(await lead()).toHaveTextContent('Project Gutenberg');
    first.unmount();

    mockApi([...base(['en']), bare, ...empties('gutenberg', '3asq', 'noorbook')]);
    mount('/search?q=dune');
    expect((await lead()).textContent).toMatch(/^DuneTakehiko.*MangaDex/); // the words alone, not an empty box
  });

  it('has no closest section when no title is close', async () => {
    mockApi([
      ...base(['en']),
      search('mangadex', page('mangadex', [hit('mangadex', 'Vagabond')])),
      ...empties('3asq', 'noorbook', 'gutenberg'),
    ]);
    mount('/search?q=dune');
    await screen.findByText('4 of 4 sites answered', { selector: 'p:not([role])' });
    expect(screen.queryByRole('region', { name: 'Closest to your search' })).not.toBeInTheDocument();
  });

  it('counts the sites that answered, not the failed ones', async () => {
    mockApi([
      ...base(['en']),
      search('3asq', problem('SOURCE_UNAVAILABLE', 503), 503),
      ...empties('mangadex', 'noorbook', 'gutenberg'),
    ]);
    mount('/search?q=x');
    expect(await screen.findByRole('status')).toBeInTheDocument();
    expect(
      await screen.findByText('3 of 4 sites answered', { selector: 'p:not([role])' }),
    ).toBeInTheDocument();
  });

  it('filters comics and books, only where the sites hold both', async () => {
    const two = sources.filter((s) => s.id === 'mangadex' || s.id === 'gutenberg');
    mockApi([
      ...base(['en'], [
        { ...two[0], id: 'mangadex', name: 'MangaDex', kinds: ['manga'] },
        { ...two[1], id: 'gutenberg', name: 'Project Gutenberg', kinds: ['book'] },
      ] as typeof sources),
      search(
        'mangadex',
        page('mangadex', [hit('mangadex', 'Comic one', { content_type: 'manga' })], { next_page: 2 }),
      ),
      search('gutenberg', page('gutenberg', [hit('gutenberg', 'Novel one', { content_type: 'book' })])),
    ]);
    mount('/search?q=zzz');
    await screen.findByRole('button', { name: /Novel one/ });
    await userEvent.click(screen.getByRole('button', { name: 'Books' }));
    expect(screen.queryByRole('button', { name: /Comic one/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'MangaDex' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'All' }));
    expect(screen.getByRole('button', { name: /Comic one/ })).toBeInTheDocument();
  });
});
