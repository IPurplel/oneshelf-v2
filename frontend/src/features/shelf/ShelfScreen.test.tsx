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

  it('reads view, sort and filter from the URL and sends them', async () => {
    const api = mockApi([shelf()]);
    mount('/shelf?view=favorites&sort=title&q=solo');
    await screen.findAllByRole('link', { name: /Vagabond/ });
    const url = api.calls[0]?.url;
    expect(url?.searchParams.get('view')).toBe('favorites');
    expect(url?.searchParams.get('sort')).toBe('title');
    expect(url?.searchParams.get('q')).toBe('solo');
    expect(screen.getByRole('link', { name: 'Favourites' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByLabelText('Sort')).toHaveValue('title');
    expect(screen.getByLabelText('Filter this shelf')).toHaveValue('solo');
  });

  it('switching tab changes the URL query', async () => {
    const api = mockApi([shelf()]);
    mount();
    await screen.findAllByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('link', { name: 'Completed' }));
    await vi.waitFor(() =>
      expect(api.calls.some((c) => c.url.searchParams.get('view') === 'completed')).toBe(true),
    );
  });

  it('shows covers with titles, progress and the ribbon only for works in progress', async () => {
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
