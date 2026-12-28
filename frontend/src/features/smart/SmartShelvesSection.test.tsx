import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { SmartQuery } from '../../api/types';
import { mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { SmartShelvesSection } from './SmartShelvesSection';
import { collections, matchItems, shelves, sources, tags } from './testdata';

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<SmartShelvesSection />, { language, session: sessionFor(owner) });

const routes = (extra: Parameters<typeof mockApi>[0] = []) =>
  mockApi([
    ...extra,
    { method: 'GET', path: '/api/smart-shelves', body: { items: shelves } },
    {
      method: 'GET',
      path: '/api/smart-shelves/s-unread/items',
      body: { smart_shelf_id: 's-unread', items: matchItems, truncated: false, total: 2 },
    },
    {
      method: 'GET',
      path: '/api/smart-shelves/s-fav/items',
      body: { smart_shelf_id: 's-fav', items: matchItems.slice(0, 1), truncated: false, total: 1 },
    },
    { method: 'GET', path: '/api/tags', body: { items: tags } },
    { method: 'GET', path: '/api/collections', body: { items: collections } },
    { method: 'GET', path: '/api/sources', body: { items: sources } },
  ]);

const previewRoute = {
  method: 'POST' as const,
  path: '/api/smart-shelves/preview',
  handler: ({ body }: { body: unknown }) => ({
    body: {
      smart_shelf_id: null,
      truncated: false,
      items: (body as { states: string[] }).states.length ? matchItems.slice(0, 1) : matchItems,
    },
  }),
};

describe('SmartShelvesSection', () => {
  it('lists shelves with their match counts and links', async () => {
    routes();
    mount();
    const link = await screen.findByRole('link', { name: /Favourite novels/ });
    expect(link).toHaveAttribute('href', '/shelf/smart/s-fav');
    expect(await screen.findByText('2 works')).toBeInTheDocument();
    expect(await screen.findByText('1 work')).toBeInTheDocument();
  });

  it('shows what is on each shelf as a run of covers', async () => {
    routes();
    mount();
    const link = await screen.findByRole('link', { name: /مانغا لم أبدأها/ });
    const row = link.closest('li') as HTMLElement;
    await waitFor(() => expect(within(row).getAllByRole('img', { hidden: true })).toHaveLength(2));
  });

  it('says what a smart shelf is when there are none', async () => {
    mockApi([{ method: 'GET', path: '/api/smart-shelves', body: { items: [] } }]);
    mount();
    expect(
      await screen.findByText('A smart shelf fills itself with the works that match your conditions.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'New smart shelf' })).toBeInTheDocument();
  });

  it('sends the order chosen at the end of the editor', async () => {
    const api = routes([
      previewRoute,
      { method: 'POST', path: '/api/smart-shelves', status: 201, body: shelves[0] },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New smart shelf' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Name'), 'By title');
    await userEvent.selectOptions(within(dialog).getByRole('combobox', { name: 'Order by' }), 'title');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    const posted = () => api.calls.find((c) => c.method === 'POST' && c.path === '/api/smart-shelves');
    await waitFor(() => expect(posted()).toBeDefined());
    expect(posted()?.body).toMatchObject({ query: { sort: 'title' } });
  });

  it('moves a shelf later with the menu', async () => {
    const api = routes([
      {
        method: 'PUT',
        path: '/api/smart-shelves/order',
        handler: () => ({ body: { items: [shelves[1], shelves[0]] } }),
      },
    ]);
    mount();
    await screen.findByRole('link', { name: /مانغا لم أبدأها/ });
    await userEvent.click(screen.getByRole('button', { name: /Options for .*مانغا لم أبدأها/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move later' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
      smart_shelf_ids: ['s-fav', 's-unread'],
    });
  });

  it('hides Move earlier on the first row and Move later on the last', async () => {
    routes();
    mount();
    await screen.findByRole('link', { name: /مانغا لم أبدأها/ });
    await userEvent.click(screen.getByRole('button', { name: /Options for .*مانغا لم أبدأها/ }));
    expect(screen.queryByRole('menuitem', { name: 'Move earlier' })).not.toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Move later' })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    await userEvent.click(screen.getByRole('button', { name: /Options for .*Favourite novels/ }));
    expect(screen.queryByRole('menuitem', { name: 'Move later' })).not.toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Move earlier' })).toBeInTheDocument();
  });

  it('refetches the list on EDIT_CONFLICT while reordering', async () => {
    const api = routes([
      { method: 'PUT', path: '/api/smart-shelves/order', status: 409, body: problem('EDIT_CONFLICT', 409) },
    ]);
    mount();
    await screen.findByRole('link', { name: /مانغا لم أبدأها/ });
    const lists = () => api.calls.filter((c) => c.method === 'GET' && c.path === '/api/smart-shelves').length;
    await userEvent.click(screen.getByRole('button', { name: /Options for .*مانغا لم أبدأها/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move later' }));
    await waitFor(() => expect(lists()).toBe(2));
  });

  it('creates a smart shelf from the editor', async () => {
    const api = routes([
      previewRoute,
      {
        method: 'POST',
        path: '/api/smart-shelves',
        status: 201,
        handler: ({ body }) => ({ body: { ...shelves[0], ...(body as object), id: 's-new' } }),
      },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New smart shelf' }));
    const dialog = await screen.findByRole('dialog', { name: 'New smart shelf' });
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Unread Isekai');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Unread' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Manhwa' }));
    await userEvent.click(await within(dialog).findByRole('button', { name: 'MangaDex' }));
    const allTags = within(dialog).getByRole('group', { name: 'Has all of these tags' });
    await userEvent.click(await within(allTags).findByRole('button', { name: 'Isekai' }));
    const onShelf = within(dialog).getByRole('radiogroup', { name: 'On my shelf' });
    await userEvent.click(within(onShelf).getByRole('radio', { name: 'Yes' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.calls.some((c) => c.method === 'POST' && c.path === '/api/smart-shelves')).toBe(true),
    );
    const body = api.calls.find((c) => c.path === '/api/smart-shelves' && c.method === 'POST')?.body as {
      op_id: string;
      name: string;
      query: SmartQuery;
    };
    expect(body.op_id).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    expect(body.name).toBe('Unread Isekai');
    expect(body.query).toMatchObject({
      v: 1,
      states: ['unread'],
      content_types: ['manhwa'],
      sources: ['mangadex'],
      tags_all: ['t-isekai'],
      on_shelf: true,
      favorite: null,
    });
  });

  it('reuses the op id when a failed save is retried', async () => {
    let attempt = 0;
    const api = routes([
      previewRoute,
      {
        method: 'POST',
        path: '/api/smart-shelves',
        handler: () => {
          attempt += 1;
          return attempt === 1
            ? { status: 500, body: problem('INTERNAL', 500) }
            : { status: 201, body: shelves[0] };
        },
      },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New smart shelf' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Mine');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await within(dialog).findByRole('alert');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.calls.filter((c) => c.method === 'POST' && c.path === '/api/smart-shelves')).toHaveLength(2),
    );
    const ids = api.calls
      .filter((c) => c.method === 'POST' && c.path === '/api/smart-shelves')
      .map((c) => (c.body as { op_id: string }).op_id);
    expect(ids[0]).toBe(ids[1]);
  });

  it('shows NAME_TAKEN on the name field', async () => {
    routes([
      previewRoute,
      { method: 'POST', path: '/api/smart-shelves', status: 409, body: problem('NAME_TAKEN', 409) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New smart shelf' }));
    const dialog = await screen.findByRole('dialog');
    const name = within(dialog).getByLabelText('Name');
    await userEvent.type(name, 'Favourite novels');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(await within(dialog).findByText(/already use this name/)).toBeInTheDocument();
    expect(name).toHaveAttribute('aria-invalid', 'true');
  });

  it('preview updates as filters change', async () => {
    const api = routes([previewRoute]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New smart shelf' }));
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText('2 works match')).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Unread' }));
    expect(await within(dialog).findByText('1 work matches', {}, { timeout: 2000 })).toBeInTheDocument();
    const previews = api.calls.filter((c) => c.path === '/api/smart-shelves/preview');
    expect(previews).toHaveLength(2);
    expect(previews[1]?.body).toMatchObject({ states: ['unread'] });
  });

  it('debounces the preview while chips are toggled quickly', async () => {
    const api = routes([previewRoute]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New smart shelf' }));
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText('2 works match');
    for (const name of ['Unread', 'Reading', 'Completed']) {
      await userEvent.click(within(dialog).getByRole('button', { name }));
    }
    await within(dialog).findByText('1 work matches', {}, { timeout: 2000 });
    expect(api.calls.filter((c) => c.path === '/api/smart-shelves/preview')).toHaveLength(2);
  });

  it.each(['en', 'ar'] as const)('has no axe violations with the editor open (%s)', async (language) => {
    routes([previewRoute]);
    const { container } = mount(language);
    await userEvent.click(
      await screen.findByRole('button', { name: language === 'en' ? 'New smart shelf' : 'رف ذكي جديد' }),
    );
    await screen.findByRole('dialog');
    await act(async () => {});
    expect(await axeViolations(document.body)).toEqual([]);
    expect(container).toBeTruthy();
  });
});
