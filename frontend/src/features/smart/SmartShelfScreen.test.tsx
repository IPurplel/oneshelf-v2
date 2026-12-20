import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import SmartShelfScreen from './SmartShelfScreen';
import { collections, matchItems, shelves, sources, tags } from './testdata';

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<SmartShelfScreen />, {
    route: '/shelf/smart/s-fav',
    path: '/shelf/smart/:shelfId',
    language,
    session: sessionFor(owner),
    routes: [{ path: '/shelf/collections', element: <p>collections reached</p> }],
  });

const base = (truncated = false) => [
  { method: 'GET' as const, path: '/api/smart-shelves/s-fav', body: shelves[1] },
  {
    method: 'GET' as const,
    path: '/api/smart-shelves/s-fav/items',
    body: { smart_shelf_id: 's-fav', items: matchItems, truncated },
  },
  { method: 'GET' as const, path: '/api/tags', body: { items: tags } },
  { method: 'GET' as const, path: '/api/collections', body: { items: collections } },
  { method: 'GET' as const, path: '/api/sources', body: { items: sources } },
  {
    method: 'POST' as const,
    path: '/api/smart-shelves/preview',
    body: { smart_shelf_id: null, items: matchItems, truncated: false },
  },
];

describe('SmartShelfScreen', () => {
  it('shows the name as the title and the works as a grid of links', async () => {
    mockApi(base());
    mount();
    expect(await screen.findByRole('heading', { level: 1, name: 'Favourite novels' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: /ون بيس/ })).toHaveAttribute('href', '/works/w-op');
    expect(screen.getByRole('link', { name: /Solo Leveling/ })).toBeInTheDocument();
    expect(screen.queryByText(/Showing the first/)).toBeNull();
  });

  it('shows truncated', async () => {
    mockApi(base(true));
    mount();
    expect(await screen.findByText(/Showing the first 2 matches/)).toBeInTheDocument();
  });

  it('says so when nothing matches', async () => {
    mockApi([
      ...base().filter((r) => !r.path.endsWith('/items')),
      {
        method: 'GET',
        path: '/api/smart-shelves/s-fav/items',
        body: { smart_shelf_id: 's-fav', items: [], truncated: false },
      },
    ]);
    mount();
    expect(await screen.findByText('Nothing matches this shelf right now.')).toBeInTheDocument();
  });

  it('shows an error with retry when the shelf is not found', async () => {
    mockApi([
      { method: 'GET', path: '/api/smart-shelves/s-fav', status: 404, body: problem('NOT_FOUND', 404) },
      { method: 'GET', path: '/api/smart-shelves/s-fav/items', status: 404, body: problem('NOT_FOUND', 404) },
    ]);
    mount();
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('edits and deletes', async () => {
    const api = mockApi([
      ...base(),
      {
        method: 'PATCH',
        path: '/api/smart-shelves/s-fav',
        handler: ({ body }) => ({ body: { ...shelves[1], ...(body as object) } }),
      },
      { method: 'DELETE', path: '/api/smart-shelves/s-fav', status: 204 },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const dialog = await screen.findByRole('dialog', { name: 'Edit smart shelf' });
    const name = within(dialog).getByLabelText('Name');
    expect(name).toHaveValue('Favourite novels');
    expect(within(dialog).getByRole('button', { name: 'Novel' })).toHaveAttribute('aria-pressed', 'true');
    await userEvent.clear(name);
    await userEvent.type(name, 'Best novels');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({ name: 'Best novels' });

    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const again = await screen.findByRole('dialog', { name: 'Edit smart shelf' });
    await userEvent.click(within(again).getByRole('button', { name: 'Delete this smart shelf' }));
    expect(within(again).getByText(/Its works stay where they are/)).toBeInTheDocument();
    await userEvent.click(within(again).getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true));
    expect(await screen.findByText('collections reached')).toBeInTheDocument();
  });

  it.each(['en', 'ar'] as const)('has no axe violations (%s)', async (language) => {
    mockApi(base());
    const { container } = mount(language);
    await screen.findByRole('link', { name: /ون بيس/ });
    expect(await axeViolations(container)).toEqual([]);
  });
});
