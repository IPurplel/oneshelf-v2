import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import CollectionsScreen from './CollectionsScreen';
import { collectionSummaries, summary } from './testdata';

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<CollectionsScreen />, {
    route: '/shelf/collections',
    path: '/shelf/collections',
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    routes: [{ path: '/shelf/collections/:id', element: <p>detail reached</p> }],
  });
const list = (items = collectionSummaries) => ({
  method: 'GET' as const,
  path: '/api/collections',
  body: { items },
});
// the smart-shelf section (P5-10) loads its own list; keep it empty here
const smart = { method: 'GET' as const, path: '/api/smart-shelves', body: { items: [] } };

describe('CollectionsScreen', () => {
  it('lists collections in order with counts', async () => {
    mockApi([list(), smart]);
    mount();
    const rows = await screen.findAllByRole('listitem');
    const names = rows.map((r) => within(r).getByRole('link').textContent);
    expect(names[0]).toContain('قبل النوم');
    expect(names[1]).toContain('Weekend binge');
    expect(names[2]).toContain('روايات عربية');
    expect(within(rows[0] as HTMLElement).getByText('3 works')).toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText('12 works')).toBeInTheDocument();
    expect(within(rows[0] as HTMLElement).getByText('قصص قصيرة وهادئة')).toBeInTheDocument();
    expect((rows[0] as HTMLElement).querySelectorAll('img').length).toBe(3);
    expect(within(rows[0] as HTMLElement).getByRole('link')).toHaveAttribute(
      'href',
      '/shelf/collections/c-1',
    );
  });

  it('says there are no works for an empty collection, in Arabic too', async () => {
    mockApi([list(), smart]);
    mount('ar');
    const rows = await screen.findAllByRole('listitem');
    expect(within(rows[2] as HTMLElement).getByText('لا أعمال')).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).queryByText(/^0 /)).not.toBeInTheDocument();
  });

  it('on a phone the new-collection button is an icon on the title line, with the same name', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as never,
    );
    mockApi([list(), smart]);
    mount();
    await screen.findAllByRole('listitem');
    await userEvent.click(screen.getByRole('button', { name: 'New collection' }));
    expect(await screen.findByRole('dialog', { name: 'New collection' })).toBeInTheDocument();
  });

  it('shows a sentence and an action when there are none', async () => {
    mockApi([list([]), smart]);
    mount();
    expect(
      await screen.findByText('No collections yet. Group works you want to keep together.'),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'New collection' }).length).toBeGreaterThan(0);
  });

  it('creates with an op id and reuses it on retry', async () => {
    let attempt = 0;
    const api = mockApi([
      list([]),
      smart,
      {
        method: 'POST',
        path: '/api/collections',
        handler: () => {
          attempt += 1;
          return attempt === 1
            ? { status: 500, body: problem('INTERNAL', 500) }
            : { status: 201, body: summary('c-9', 'Manga night') };
        },
      },
    ]);
    mount();
    await userEvent.click(
      (await screen.findAllByRole('button', { name: 'New collection' }))[0] as HTMLElement,
    );
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Manga night');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await within(dialog).findByText(/The server hit an error/);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.calls.filter((c) => c.method === 'POST').length).toBe(2));
    const posts = api.calls
      .filter((c) => c.method === 'POST')
      .map((c) => c.body as { op_id: string; name: string });
    expect(posts[0]?.op_id).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    expect(posts[1]?.op_id).toBe(posts[0]?.op_id);
    expect(posts[1]?.name).toBe('Manga night');
  });

  it('shows NAME_TAKEN on the name field', async () => {
    mockApi([
      list([]),
      smart,
      { method: 'POST', path: '/api/collections', status: 409, body: problem('NAME_TAKEN', 409) },
    ]);
    mount();
    await userEvent.click(
      (await screen.findAllByRole('button', { name: 'New collection' }))[0] as HTMLElement,
    );
    const dialog = await screen.findByRole('dialog');
    const name = within(dialog).getByLabelText('Name');
    await userEvent.type(name, 'Weekend binge');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    const message = await within(dialog).findByText('You already use this name. Choose a different one.');
    expect(name).toHaveAccessibleDescription(expect.stringContaining('You already use this name'));
    expect(message).toBeInTheDocument();
  });

  it('renames through the menu with a PATCH', async () => {
    const api = mockApi([
      list(),
      smart,
      { method: 'PATCH', path: '/api/collections/c-2', body: summary('c-2', 'Weekend') },
    ]);
    mount();
    await screen.findAllByRole('listitem');
    await userEvent.click(screen.getByRole('button', { name: 'Options for Weekend binge' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Rename' }));
    const dialog = await screen.findByRole('dialog');
    const name = within(dialog).getByLabelText('Name');
    await userEvent.clear(name);
    await userEvent.type(name, 'Weekend');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ name: 'Weekend', description: null });
  });

  it('moves a collection with buttons and keyboard', async () => {
    const api = mockApi([
      list(),
      smart,
      { method: 'PUT', path: '/api/collections/order', body: { items: collectionSummaries } },
    ]);
    mount();
    await screen.findAllByRole('listitem');
    // first row: no "Move earlier"
    await userEvent.click(screen.getByRole('button', { name: /Options for .*قبل النوم/ }));
    expect(screen.queryByRole('menuitem', { name: 'Move earlier' })).not.toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    // second row, by keyboard only: Enter opens (focus on Rename), ArrowDown reaches "Move earlier", Enter selects
    screen.getByRole('button', { name: 'Options for Weekend binge' }).focus();
    await userEvent.keyboard('{Enter}');
    await userEvent.keyboard('{ArrowDown}{Enter}');
    await waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
      collection_ids: ['c-2', 'c-1', 'c-3'],
    });
  });

  it('refetches on EDIT_CONFLICT while moving', async () => {
    const api = mockApi([
      list(),
      smart,
      { method: 'PUT', path: '/api/collections/order', status: 409, body: problem('EDIT_CONFLICT', 409) },
    ]);
    mount();
    await screen.findAllByRole('listitem');
    await userEvent.click(screen.getByRole('button', { name: 'Options for Weekend binge' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move later' }));
    await waitFor(() =>
      expect(api.calls.filter((c) => c.method === 'GET' && c.path === '/api/collections').length).toBe(2),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('changed from another device');
  });

  it('deleting asks first and keeps the works', async () => {
    const api = mockApi([list(), smart, { method: 'DELETE', path: '/api/collections/c-3', status: 204 }]);
    mount();
    await screen.findAllByRole('listitem');
    await userEvent.click(screen.getByRole('button', { name: /Options for .*روايات عربية/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Delete' }));
    const dialog = await screen.findByRole('dialog');
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
    expect(within(dialog).getByText(/The works stay on your shelf/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete collection' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true));
  });

  it('shows an error state with retry', async () => {
    mockApi([
      { method: 'GET', path: '/api/collections', status: 500, body: problem('INTERNAL', 500) },
      smart,
    ]);
    mount();
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('renders in %s and passes axe', async (language) => {
    mockApi([list(), smart]);
    const { container } = mount(language);
    await screen.findAllByRole('listitem');
    expect(await axeViolations(container)).toEqual([]);
    if (language === 'ar') expect(screen.getByRole('button', { name: 'مجموعة جديدة' })).toBeInTheDocument();
  });
});
