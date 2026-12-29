import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import ShelfScreen from './ShelfScreen';
import { shelfItems } from './testdata';

const mount = (route = '/shelf', language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<ShelfScreen />, {
    route,
    path: '/shelf',
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    routes: [{ path: '/search', element: <p>search reached</p> }],
  });
const shelf = (items = shelfItems) => ({ method: 'GET' as const, path: '/api/shelf', body: { items } });

describe('ShelfScreen', () => {
  it('staggers the grid: the list is os-stagger and every cell carries its --i index', async () => {
    mockApi([shelf()]);
    mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    const list = screen.getAllByRole('listitem')[0]?.parentElement;
    expect(list?.className).toContain('os-stagger');
    const cells = Array.from(list?.children ?? []) as HTMLElement[];
    expect(cells.length).toBeGreaterThan(1);
    for (const [i, cell] of cells.entries()) expect(cell.style.getPropertyValue('--i')).toBe(String(i));
  });

  it('a long shelf draws only what is near the screen and does not animate hundreds of books in', async () => {
    const many = Array.from({ length: 80 }, (_, i) => {
      const item = shelfItems[i % shelfItems.length] as (typeof shelfItems)[number];
      return { ...item, work: { ...item.work, id: `w-${i}` } };
    });
    mockApi([shelf(many)]);
    mount();
    const cells = await screen.findAllByRole('listitem');
    expect(cells).toHaveLength(80);
    expect(cells[0]?.className).toContain('content-visibility:auto');
    expect(cells[0]?.parentElement?.className).not.toContain('os-stagger');
  });

  it('reads view, sort and filter from the URL and sends them', async () => {
    const api = mockApi([shelf()]);
    mount('/shelf?view=favorites&sort=title&q=solo');
    await screen.findAllByRole('link', { name: /Vagabond/ });
    const url = api.calls[0]?.url;
    expect(url?.searchParams.get('view')).toBe('favorites');
    expect(url?.searchParams.get('sort')).toBe('title');
    expect(url?.searchParams.get('q')).toBe('solo');
    expect(screen.getByRole('button', { name: 'Favourites' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'All' })).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByLabelText('Sort')).toHaveValue('title');
    expect(screen.getByLabelText('Filter this shelf')).toHaveValue('solo');
  });

  it('switching view changes the URL query', async () => {
    const api = mockApi([shelf()]);
    mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: 'Completed' }));
    await vi.waitFor(() =>
      expect(api.calls.some((c) => c.url.searchParams.get('view') === 'completed')).toBe(true),
    );
  });

  it('shows covers with titles and progress', async () => {
    mockApi([shelf()]);
    mount();
    const vagabond = (await screen.findAllByRole('link', { name: /Vagabond/ }))[0] as HTMLElement;
    expect(vagabond).toHaveAttribute('href', '/works/w-vg');
    expect(within(vagabond).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '43');
  });

  it.each([
    ['all', 'Your shelf is empty. Add a work from its page with “Add to shelf”.'],
    ['favorites', 'No favourites yet.'],
    ['completed', 'No completed works yet.'],
  ])('empty state for %s', async (view, text) => {
    mockApi([shelf([])]);
    mount(`/shelf?view=${view}`);
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it('empty filtered state names the query', async () => {
    mockApi([shelf([])]);
    mount('/shelf?q=zzz');
    expect(await screen.findByText('Nothing on your shelf matches “zzz”.')).toBeInTheDocument();
  });

  it.each([
    ['reading', 'Show all works'],
    ['completed', 'Show all works'],
    ['favorites', 'Show all works'],
  ])('the empty %s view leads back to the whole shelf', async (view, action) => {
    mockApi([shelf([])]);
    const { router } = mount(`/shelf?view=${view}`);
    await userEvent.click(await screen.findByRole('button', { name: action }));
    expect(router.state.location.search).toBe('');
  });

  it('a filter that finds nothing offers to clear it', async () => {
    mockApi([shelf([])]);
    const { router } = mount('/shelf?q=zzz&view=favorites&sort=title');
    await screen.findByText(/zzz/);
    // the field has one of its own; this is the one under the message
    await userEvent.click(screen.getAllByRole('button', { name: 'Clear search' }).at(-1) as HTMLElement);
    await vi.waitFor(() => expect(router.state.location.search).toBe('?view=favorites&sort=title'));
    expect(screen.getByLabelText('Filter this shelf')).toHaveValue('');
    expect(screen.getByLabelText('Filter this shelf')).toHaveFocus();
  });

  it('the clear button inside the search field leaves the focus in the field', async () => {
    mockApi([shelf()]);
    mount('/shelf?q=vag');
    await userEvent.click((await screen.findAllByRole('button', { name: 'Clear search' }))[0] as HTMLElement);
    expect(screen.getByLabelText('Filter this shelf')).toHaveFocus();
  });

  it('a wide screen shows the search field at once, with no icon to open it', async () => {
    mockApi([shelf()]);
    mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    expect(screen.getByLabelText('Filter this shelf')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Search your shelf' })).not.toBeInTheDocument();
  });

  it('on a phone the search field opens from an icon, takes focus, and Escape closes and clears it', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as never,
    );
    mockApi([shelf()]);
    const { router } = mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    const toggle = screen.getByRole('button', { name: 'Search your shelf' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    const field = screen.getByLabelText('Filter this shelf');
    expect(field).toHaveFocus();
    await userEvent.type(field, 'solo');
    await vi.waitFor(() => expect(router.state.location.search).toBe('?q=solo'));
    await userEvent.keyboard('{Escape}');
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveFocus();
    await vi.waitFor(() => expect(router.state.location.search).toBe(''));
  });

  it('has one heading, and the sections are the title line with the open one marked', async () => {
    mockApi([shelf()]);
    mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    expect(screen.getByRole('heading', { level: 1, name: 'My shelf' })).toBeInTheDocument();
    const sections = screen.getByRole('navigation', { name: 'Shelf sections' });
    expect(within(sections).getByRole('link', { name: 'Shelf' })).toHaveAttribute('aria-current', 'page');
  });

  it('on a phone the order ends the line of views and still says its choice', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as never,
    );
    mockApi([shelf()]);
    mount('/shelf?sort=title');
    await screen.findAllByRole('link', { name: /Vagabond/ });
    const sort = screen.getByRole('combobox', { name: 'Sort' });
    expect(sort).toHaveDisplayValue('Title');
    const views = screen.getByRole('group', { name: 'Shelf view' });
    expect(views.parentElement).toContainElement(sort);
  });

  it('under a title stands the author, else the kind of work', async () => {
    const first = shelfItems[0] as (typeof shelfItems)[number];
    mockApi([
      shelf([
        {
          ...first,
          work: { ...first.work, id: 'w-a', title: 'Nameless', creator: null, content_type: 'book' },
        },
        { ...first, work: { ...first.work, id: 'w-b', title: 'Signed', creator: 'Jane Austen' } },
      ]),
    ]);
    mount();
    expect(await screen.findByRole('link', { name: /Nameless/ })).toHaveTextContent('Book');
    expect(screen.getByRole('link', { name: /Signed/ })).toHaveTextContent('Jane Austen');
  });

  it('empty shelf offers Search', async () => {
    mockApi([shelf([])]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Search' }));
    expect(await screen.findByText('search reached')).toBeInTheDocument();
  });

  it('error state retries', async () => {
    mockApi([{ method: 'GET', path: '/api/shelf', status: 500, body: problem('INTERNAL', 500) }]);
    mount();
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('the row menu toggles favourite (E16) and removal asks first, noting progress is kept', async () => {
    const api = mockApi([
      shelf(),
      { method: 'PATCH', path: '/api/shelf/w-vg', body: {} },
      { method: 'DELETE', path: '/api/shelf/w-vg', status: 204 },
    ]);
    mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Add to favourites' }));
    expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ is_favorite: true });

    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Remove from shelf' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/Your reading progress is kept/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true));
  });

  it.each(['ar', 'en'] as const)('renders in %s and passes axe', async (language) => {
    mockApi([shelf()]);
    const { container } = mount('/shelf', language);
    await screen.findAllByRole('link', { name: /Vagabond/ });
    expect(await axeViolations(container)).toEqual([]);
    if (language === 'ar') expect(screen.getByRole('heading', { name: 'رفّي' })).toBeInTheDocument();
  });

  it('badges followed works from one summary request for the whole shelf', async () => {
    const api = mockApi([
      shelf(),
      {
        method: 'GET',
        path: '/api/follows/summary',
        body: { unread: 3, works: [{ work_id: 'w-vg', new_units: 3 }] },
      },
    ]);
    mount();
    expect(await screen.findByText('3 new chapters')).toBeInTheDocument();
    expect(screen.getAllByText(/new chapter/)).toHaveLength(1);
    expect(api.calls.filter((c) => c.path === '/api/follows/summary')).toHaveLength(1);
  });
});

describe('ShelfScreen filter box', () => {
  it('follows a q that changes from outside and does not bring the old one back', async () => {
    mockApi([shelf()]);
    const { router } = mount('/shelf?q=solo');
    await screen.findAllByRole('link', { name: /Vagabond/ });
    await act(() => router.navigate('/shelf'));
    await act(() => new Promise((resolve) => setTimeout(resolve, 450)));
    expect(screen.getByLabelText('Filter this shelf')).toHaveValue('');
    expect(router.state.location.search).toBe('');
  });

  it('a view chosen while the filter is still being typed is kept', async () => {
    const api = mockApi([shelf()]);
    mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    await userEvent.type(screen.getByLabelText('Filter this shelf'), 'solo');
    await userEvent.selectOptions(screen.getByLabelText('Sort'), 'title');
    const last = () => api.calls.filter((c) => c.path === '/api/shelf').at(-1)?.url.searchParams;
    await vi.waitFor(() => expect(last()?.get('q')).toBe('solo'));
    expect(last()?.get('sort')).toBe('title');
    expect(screen.getByLabelText('Sort')).toHaveValue('title');
  });

  it('says so when a menu action or the removal fails, and forgets it the next time', async () => {
    mockApi([
      shelf(),
      { method: 'PATCH', path: /^\/api\/shelf\//, status: 503, body: problem('INTERNAL', 503) },
      { method: 'DELETE', path: /^\/api\/shelf\//, status: 503, body: problem('INTERNAL', 503) },
    ]);
    mount();
    const menu = (await screen.findAllByRole('button', { name: /Vagabond/ }))[0] as HTMLElement;
    await userEvent.click(menu);
    await userEvent.click(await screen.findByRole('menuitem', { name: /favourite/i }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    await userEvent.click(menu);
    await userEvent.click(await screen.findByRole('menuitem', { name: /Remove/ }));
    let dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: /Remove/ }));
    expect(await within(dialog).findByRole('alert')).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await userEvent.click(menu);
    await userEvent.click(await screen.findByRole('menuitem', { name: /Remove/ }));
    dialog = await screen.findByRole('dialog');
    expect(within(dialog).queryByRole('alert')).toBeNull();
  });
});
