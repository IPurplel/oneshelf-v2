import { act, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { type ComponentProps, useLayoutEffect, useState } from 'react';
import type { Listing, ProfileSettings, UiLanguage } from '../../api/types';
import { I18nProvider } from '../../i18n';
import { member, mockApi, renderWithProviders, sessionFor } from '../../test';
import { listing, sources } from '../shelf/testdata';
import SearchScreen from './SearchScreen';

/** how often each book and each shelf's header were drawn */
const drawn = vi.hoisted(() => new Map<string, number>());
/** how many books, and how many covers, stood in the row when its first one appeared */
const firstRow = vi.hoisted(() => ({ books: 0, covers: 0 }));
vi.mock('../../components/BookTile', async (original) => {
  const { BookTile } = await original<typeof import('../../components/BookTile')>();
  return {
    BookTile: (props: ComponentProps<typeof BookTile>) => {
      drawn.set(props.title, (drawn.get(props.title) ?? 0) + 1);
      useLayoutEffect(() => {
        if (props.title !== 'Book 0') return;
        firstRow.books = document.querySelectorAll('section ul > li').length;
        firstRow.covers = document.querySelectorAll('section ul > li img').length;
      }, [props.title]);
      return <BookTile {...props} />;
    },
  };
});
vi.mock('../../components/SectionHeader', async (original) => {
  const { SectionHeader } = await original<typeof import('../../components/SectionHeader')>();
  return {
    SectionHeader: (props: ComponentProps<typeof SectionHeader>) => {
      drawn.set(`#${props.id}`, (drawn.get(`#${props.id}`) ?? 0) + 1);
      return <SectionHeader {...props} />;
    },
  };
});

const settings: ProfileSettings = {
  content_languages: ['en'],
  reader_pages: { mode: 'paged', direction: 'auto', fit: 'width', spread: 'auto' },
  reader_book: { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6, measure: 'normal' },
  auto_download: { next_units: 0 },
  discover_sources: null,
  content_filter: { mangadex: ['safe', 'suggestive'] },
};
type Book = Partial<Listing> & { title: string };
const page = (source_id: string, books: Book[], extra = {}) => ({
  source_id,
  query: 'x',
  page: 1,
  items: books.map((book) => listing({ source_id, source_key: book.title, ...book })),
  next_page: null,
  resolved_from_url: false,
  hidden_by_filter: 0,
  ...extra,
});
const [one, two] = sources as [(typeof sources)[number], (typeof sources)[number]];
const base = (items = [one]) => [
  { method: 'GET' as const, path: '/api/sources', body: { items } },
  { method: 'GET' as const, path: '/api/me/settings', body: settings },
];
const search = (id: string, body: unknown, more = {}) => ({
  method: 'GET' as const,
  path: `/api/sources/${id}/search`,
  body,
  ...more,
});
const mount = (ui = <SearchScreen />) =>
  renderWithProviders(ui, {
    route: '/search?q=zzz',
    path: '/search',
    session: sessionFor(member),
    routes: [{ path: '/works/:id', element: <p>work reached</p> }],
  });
let setLanguage: (language: UiLanguage) => void = () => {};
/** the screen in a UI language that can be changed under it */
function InLanguage() {
  const [language, set] = useState<UiLanguage>('en');
  setLanguage = set;
  return (
    <I18nProvider language={language}>
      <SearchScreen />
    </I18nProvider>
  );
}
const inWindow = (width: number, desktop: boolean) => {
  vi.stubGlobal('innerWidth', width);
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query) => ({ matches: desktop, media: query, addEventListener() {}, removeEventListener() {} }) as never,
  );
};
const forty: Book[] = Array.from({ length: 40 }, (_, i) => ({ title: `Book ${i}`, cover_id: `c-${i}` }));
const covers = () => document.querySelectorAll('section ul > li img').length;

beforeEach(() => {
  drawn.clear();
  firstRow.books = 0;
  firstRow.covers = 0;
  inWindow(390, false);
});
afterEach(() => vi.unstubAllGlobals());

it("one source's answer draws neither the shelves of the others again nor their books", async () => {
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  mockApi([
    ...base([one, two]),
    search(one.id, page(one.id, [{ title: 'Early one' }, { title: 'Early two' }])),
    search(two.id, page(two.id, [{ title: 'Late one' }]), { wait }),
  ]);
  mount();
  await screen.findAllByText('Early two');
  await screen.findByText(/1 of 2 sites/);
  const before = new Map(drawn);
  release();
  await screen.findAllByText('Late one');
  await waitFor(() => expect(screen.queryByText(/1 of 2 sites/)).toBeNull());
  for (const what of [`#src-${one.id}`, 'Early one', 'Early two']) {
    expect(before.get(what)).toBeGreaterThan(0);
    expect(drawn.get(what)).toBe(before.get(what));
  }
});

it('the next page of a site is added without drawing the books before it again', async () => {
  mockApi([
    ...base(),
    search(one.id, undefined, {
      handler: ({ url }: { url: URL }) => ({
        body:
          url.searchParams.get('page') === '2'
            ? page(one.id, [{ title: 'On page two' }], { page: 2 })
            : page(one.id, [{ title: 'On page one' }], { next_page: 2 }),
      }),
    }),
  ]);
  mount();
  await screen.findAllByText('On page one');
  const before = drawn.get('On page one');
  await userEvent.click(screen.getByRole('button', { name: /^More from/ }));
  await screen.findAllByText('On page two');
  expect(drawn.get('On page one')).toBe(before);
});

it('a row stands with all its books from the start, so nothing under it moves and Back finds its place', async () => {
  mockApi([
    ...base(),
    search(one.id, page(one.id, forty)),
    { method: 'POST', path: '/api/works/resolve', body: { work_id: 'w-1' } },
  ]);
  const { router } = mount();
  await screen.findAllByText('Book 39');
  expect(firstRow.books).toBe(40);
  // the covers out of sight are the only thing that comes after
  expect(firstRow.covers).toBe(4);
  await waitFor(() => expect(covers()).toBe(40));

  await act(() => router.navigate('/works/w-1'));
  expect(screen.getByText('work reached')).toBeInTheDocument();
  firstRow.books = 0;
  await act(() => router.navigate(-1));
  expect(firstRow).toEqual({ books: 40, covers: 40 });
});

it('the covers that wait come when the page is idle, within a second at the latest', async () => {
  const waiting: { go: () => void; timeout: number | undefined; id: number }[] = [];
  const cancelled: number[] = [];
  vi.stubGlobal('requestIdleCallback', (go: () => void, options?: { timeout: number }) => {
    waiting.push({ go, timeout: options?.timeout, id: waiting.length + 1 });
    return waiting.length;
  });
  vi.stubGlobal('cancelIdleCallback', (id: number) => cancelled.push(id));
  mockApi([...base(), search(one.id, page(one.id, forty))]);
  const { unmount } = mount();
  await screen.findAllByText('Book 39');
  expect(covers()).toBe(4);
  const last = waiting.at(-1);
  expect(last?.timeout).toBe(1000);
  act(() => last?.go());
  expect(covers()).toBe(40);
  unmount();
  expect(cancelled).toEqual(waiting.map(({ id }) => id));
});

it('another UI language renames the languages under books that are already there', async () => {
  mockApi([
    ...base(),
    search(
      one.id,
      page(one.id, [
        { title: 'No author', creator: null, languages: ['fr', 'en'] },
        { title: 'With author', creator: 'Colette', languages: ['fr'] },
        { title: 'Read first', creator: 'Austen', languages: ['en'] },
      ]),
    ),
  ]);
  mount(<InLanguage />);
  const line = (title: string) => screen.getByRole('button', { name: new RegExp(title) }).textContent;
  await screen.findAllByText('No author');
  expect(line('No author')).toMatch(/French.*English/);
  expect(line('With author')).toContain('Colette, French');
  expect(line('Read first')).toMatch(/Austen$/); // the language this person reads first is not said beside an author
  act(() => setLanguage('ar'));
  expect(line('No author')).toMatch(/الفرنسية.*الإنجليزية/);
  expect(line('With author')).toContain('Colette، الفرنسية');
  expect(line('Read first')).toMatch(/Austen$/);
});

describe('covers on screen from the start', () => {
  const eager = (root: ParentNode | null | undefined) =>
    [...(root?.querySelectorAll('img') ?? [])].filter((img) => img.getAttribute('loading') === 'eager')
      .length;
  const shelf = (id: string) => document.getElementById(`src-${id}`)?.closest('section');
  // the books seen in a real browser at that width (whole or cut)
  it.each([
    [320, false, 3],
    [390, false, 4],
    [430, false, 4],
    [640, false, 4],
    [768, false, 5],
    [768, true, 5],
    [1023, false, 7],
    [1024, true, 6],
    [1280, true, 7],
    [1440, true, 8],
    [1920, true, 9],
    [2560, true, 9],
  ])('%i px (desktop layout: %s): %i books of a shelf', async (width, desktop, books) => {
    inWindow(width, desktop);
    mockApi([...base(), search(one.id, page(one.id, forty))]);
    mount();
    await screen.findAllByText('Book 39');
    expect(eager(shelf(one.id))).toBe(books);
    expect(shelf(one.id)?.querySelector('ul > li img')).toHaveAttribute('loading', 'eager');
  });

  it('only of the first two shelves with books, and of the three closest', async () => {
    const books = (id: string) =>
      Array.from({ length: 6 }, (_, i) => ({ title: `zzz ${id} ${i}`, cover_id: `${id}-${i}` }));
    // the order for a reader of English: MangaDex, Project Gutenberg, 3asq, Noor Book
    mockApi([
      ...base(sources),
      search('mangadex', page('mangadex', [])),
      search('gutenberg', page('gutenberg', books('gutenberg'))),
      search('3asq', page('3asq', books('3asq'))),
      search('noorbook', page('noorbook', books('noorbook'))),
    ]);
    mount();
    await screen.findByText(/No results for/);
    await waitFor(() => expect(shelf('noorbook')?.querySelectorAll('img')).toHaveLength(6));
    expect(eager(shelf('gutenberg'))).toBe(4);
    expect(eager(shelf('3asq'))).toBe(4);
    expect(eager(shelf('noorbook'))).toBe(0);
    const closest = document.getElementById('search-closest')?.closest('section');
    expect(closest?.querySelectorAll('img').length).toBeGreaterThan(3);
    expect(eager(closest)).toBe(3);
  });
});
