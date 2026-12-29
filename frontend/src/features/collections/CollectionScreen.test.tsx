import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import CollectionScreen from './CollectionScreen';
import { collectionDetail } from './testdata';

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<CollectionScreen />, {
    route: '/shelf/collections/c-1',
    path: '/shelf/collections/:collectionId',
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    routes: [{ path: '/shelf/collections', element: <p>collections reached</p> }],
  });
const detail = (over = {}) => ({
  method: 'GET' as const,
  path: '/api/collections/c-1',
  body: collectionDetail(over),
});

describe('CollectionScreen', () => {
  it('shows the name, description and the members as work tiles', async () => {
    mockApi([detail()]);
    mount();
    expect(await screen.findByRole('heading', { name: 'قبل النوم' })).toBeInTheDocument();
    expect(screen.getByText('قصص قصيرة وهادئة')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Vagabond/ })).toHaveAttribute('href', '/works/w-vg');
    expect(screen.getByRole('link', { name: /الأيام/ })).toBeInTheDocument();
  });

  it('detail shows hidden count without names', async () => {
    mockApi([detail({ hidden_count: 2 })]);
    mount();
    expect(await screen.findByText('2 works are hidden for this profile.')).toBeInTheDocument();
  });

  it('no hidden line when nothing is hidden', async () => {
    mockApi([detail()]);
    mount();
    await screen.findByRole('heading', { name: 'قبل النوم' });
    expect(screen.queryByText(/hidden for this profile/)).not.toBeInTheDocument();
  });

  it('member menu removes and reorders', async () => {
    const api = mockApi([
      detail(),
      { method: 'PUT', path: '/api/collections/c-1/items/order', body: collectionDetail() },
      { method: 'DELETE', path: '/api/collections/c-1/items/w-vg', status: 204 },
    ]);
    mount();
    await screen.findByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move earlier' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ work_ids: ['w-vg', 'w-ay', 'w-sl'] });
    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Remove from collection' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true));
  });

  it('offers Add to shelf only for a work that is not on the shelf', async () => {
    const api = mockApi([detail(), { method: 'PUT', path: '/api/shelf/w-vg', body: {} }]);
    mount();
    await screen.findByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: /Options for .*الأيام/ }));
    expect(screen.queryByRole('menuitem', { name: 'Add to shelf' })).not.toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Add to shelf' }));
    await waitFor(() =>
      expect(api.calls.some((c) => c.method === 'PUT' && c.path === '/api/shelf/w-vg')).toBe(true),
    );
  });

  it('says so when adding to the shelf fails', async () => {
    mockApi([
      detail(),
      { method: 'PUT', path: '/api/shelf/w-vg', status: 503, body: problem('INTERNAL', 503) },
    ]);
    mount();
    await screen.findByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Add to shelf' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('stops offering Add to shelf once the work is on the shelf', async () => {
    let added = false;
    const api = mockApi([
      {
        method: 'GET',
        path: '/api/collections/c-1',
        handler: () => {
          const d = collectionDetail();
          return {
            body: {
              ...d,
              items: d.items.map((i) => (i.work.id === 'w-vg' ? { ...i, on_shelf: added } : i)),
            },
          };
        },
      },
      {
        method: 'PUT',
        path: '/api/shelf/w-vg',
        handler: () => {
          added = true;
          return { body: {} };
        },
      },
    ]);
    mount();
    await screen.findByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Add to shelf' }));
    await waitFor(() => expect(api.calls.filter((c) => c.method === 'GET').length).toBe(2));
    await userEvent.click(await screen.findByRole('button', { name: 'Options for Vagabond' }));
    expect(screen.queryByRole('menuitem', { name: 'Add to shelf' })).not.toBeInTheDocument();
  });

  it('refetches on EDIT_CONFLICT while reordering', async () => {
    const api = mockApi([
      detail(),
      {
        method: 'PUT',
        path: '/api/collections/c-1/items/order',
        status: 409,
        body: problem('EDIT_CONFLICT', 409),
      },
    ]);
    mount();
    await screen.findByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: 'Options for Vagabond' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move later' }));
    await waitFor(() => expect(api.calls.filter((c) => c.method === 'GET').length).toBe(2));
  });

  it('empty collection says so', async () => {
    mockApi([detail({ items: [], item_count: 0 })]);
    mount();
    expect(
      await screen.findByText('Nothing here yet. Add works from their pages with “Add to collection”.'),
    ).toBeInTheDocument();
  });

  it('a collection whose works are all hidden says that, not that it is empty', async () => {
    mockApi([detail({ items: [], item_count: 0, hidden_count: 2 })]);
    mount();
    expect(await screen.findByText('2 works are hidden for this profile.')).toBeInTheDocument();
    expect(screen.queryByText(/Nothing here yet/)).not.toBeInTheDocument();
  });

  it('the header says how many works it has and can rename or delete the collection', async () => {
    const api = mockApi([detail(), { method: 'DELETE', path: '/api/collections/c-1', status: 204 }]);
    mount();
    expect(await screen.findByText('3 works')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Options for .*قبل النوم/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Rename' }));
    expect(within(await screen.findByRole('dialog')).getByLabelText('Name')).toHaveValue('قبل النوم');
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await userEvent.click(screen.getByRole('button', { name: /Options for .*قبل النوم/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Delete' }));
    await userEvent.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete collection' }),
    );
    expect(await screen.findByText('collections reached')).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'DELETE' && c.path === '/api/collections/c-1')).toBe(true);
  });

  it('a missing collection is an error state', async () => {
    mockApi([{ method: 'GET', path: '/api/collections/c-1', status: 404, body: problem('NOT_FOUND', 404) }]);
    mount();
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('renders in %s and passes axe', async (language) => {
    mockApi([detail({ hidden_count: 1 })]);
    const { container } = mount(language);
    await screen.findByRole('heading', { name: 'قبل النوم' });
    expect(await axeViolations(container)).toEqual([]);
    expect(within(container).getAllByRole('list').length).toBeGreaterThan(0);
  });
});
