import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type {
  CollectionList,
  CollectionSummary,
  Note,
  Tag,
  WorkAnnotations,
  WorkCorrection,
  WorkTags,
} from '../../api/types';
import { ar } from '../../i18n/strings/organise';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { WorkOrganiseSlot } from './WorkOrganiseSlot';

const at = '2026-12-19T07:00:00Z';
const col = (id: string, name: string, has: boolean): CollectionSummary => ({
  id,
  name,
  description: null,
  item_count: 3,
  cover_ids: [],
  has_work: has,
  created_at: at,
  updated_at: at,
});
const tag = (id: string, name: string, n = 1): Tag => ({ id, name, work_count: n });
const noNote: Note = { work_id: 'w-op', text: '', revision: 0, updated_at: null };
const noCorrection: WorkCorrection = {
  work_id: 'w-op',
  title: null,
  content_type: null,
  reading_direction: null,
  source_title: 'ONE PIECE',
  source_content_type: 'manga',
  updated_at: null,
};
const annotations = (n: number): WorkAnnotations => ({
  work_id: 'w-op',
  groups: n
    ? [
        {
          unit: { id: 'u1', track_id: 't', title: null, number: '1' },
          bookmarks: Array.from({ length: n }, (_, i) => ({
            id: `b${i}`,
            unit_id: 'u1',
            work_id: 'w-op',
            locator: { kind: 'pages', page_index: i, page_count: 10 },
            label: null,
            created_at: at,
            updated_at: at,
          })) as never,
          highlights: [],
        },
      ]
    : [],
});

interface Over {
  collections?: CollectionSummary[];
  tags?: Tag[];
  workTags?: Tag[];
  note?: Note;
  annotations?: WorkAnnotations;
  correction?: WorkCorrection;
  extra?: object[];
}
function api(over: Over = {}) {
  const collections: CollectionList = {
    items: over.collections ?? [col('c1', 'للقراءة لاحقًا', true), col('c2', 'Favourites', false)],
  };
  return mockApi([
    ...((over.extra ?? []) as never[]),
    { method: 'GET', path: '/api/collections', body: collections },
    {
      method: 'GET',
      path: '/api/tags',
      body: { items: over.tags ?? [tag('t1', 'Isekai'), tag('t2', 'أكشن')] },
    },
    {
      method: 'GET',
      path: '/api/works/w-op/tags',
      body: { work_id: 'w-op', tags: over.workTags ?? [tag('t1', 'Isekai')] } satisfies WorkTags,
    },
    { method: 'GET', path: '/api/works/w-op/note', body: over.note ?? noNote },
    { method: 'GET', path: '/api/works/w-op/annotations', body: over.annotations ?? annotations(2) },
    { method: 'GET', path: '/api/works/w-op/correction', body: over.correction ?? noCorrection },
  ]);
}
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<WorkOrganiseSlot workId="w-op" />, {
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    route: '/works/w-op',
    path: '/works/:workId',
  });

describe('WorkOrganiseSlot', () => {
  it('adds to and removes from collections with toggle chips', async () => {
    const m = api({
      extra: [
        { method: 'PUT', path: '/api/collections/c2/items/w-op', status: 204 },
        { method: 'DELETE', path: '/api/collections/c1/items/w-op', status: 204 },
      ],
    });
    mount();
    expect(await screen.findByText('للقراءة لاحقًا')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Add to collection' }));
    const dialog = await screen.findByRole('dialog');
    const first = within(dialog).getByRole('button', { name: 'للقراءة لاحقًا' });
    const second = within(dialog).getByRole('button', { name: 'Favourites' });
    expect(first).toHaveAttribute('aria-pressed', 'true');
    expect(second).toHaveAttribute('aria-pressed', 'false');
    await userEvent.click(second);
    await waitFor(() =>
      expect(m.calls.some((c) => c.method === 'PUT' && c.path.endsWith('/c2/items/w-op'))).toBe(true),
    );
    await userEvent.click(first);
    await waitFor(() =>
      expect(m.calls.some((c) => c.method === 'DELETE' && c.path.endsWith('/c1/items/w-op'))).toBe(true),
    );
  });

  it('lists collection names with a Latin comma in English, each name in a bdi', async () => {
    api({ collections: [col('c1', 'Summer reading', true), col('c2', 'Re-read later', true)] });
    mount('en');
    const line = (await screen.findByText('Summer reading')).closest('p');
    expect(line?.textContent).toBe('In: Summer reading, Re-read later');
    expect(line?.textContent).not.toContain('،');
    expect(line?.querySelectorAll('bdi')).toHaveLength(2);
  });

  it('lists collection names with the Arabic comma in Arabic', async () => {
    api({ collections: [col('c1', 'صيف', true), col('c2', 'لاحقًا', true)] });
    mount('ar');
    const line = (await screen.findByText('صيف')).closest('p');
    expect(line?.textContent).toMatch(/صيف.*لاحقًا/);
  });

  it('keeps the add-to-collection button at the 44 px touch size', async () => {
    api();
    mount();
    expect(await screen.findByRole('button', { name: 'Add to collection' })).toHaveClass('min-h-11');
  });

  it('on phones the panel is one summary row that expands on tap', async () => {
    api({ note: { work_id: 'w-op', text: 'ملاحظة', revision: 1, updated_at: at } });
    mount();
    const toggle = await screen.findByRole('button', { name: /^1 collection/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await waitFor(() => expect(toggle).toHaveTextContent('1 collection'));
    expect(toggle).toHaveTextContent('1 tag');
    expect(toggle).toHaveTextContent('Note');
    const body = document.getElementById(toggle.getAttribute('aria-controls') ?? '');
    expect(body).toHaveClass('hidden');
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(body).not.toHaveClass('hidden');
    expect(body).toHaveClass('flex');
  });

  it('creates a collection from the sheet', async () => {
    const m = api({
      extra: [
        {
          method: 'POST',
          path: '/api/collections',
          status: 201,
          handler: ({ body }: { body: { name: string } }) => ({
            body: col('c9', body.name, false),
          }),
        },
        { method: 'PUT', path: '/api/collections/c9/items/w-op', status: 204 },
      ],
    });
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Add to collection' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('New collection'), 'Summer reads');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create and add' }));
    await waitFor(() => expect(m.calls.some((c) => c.path === '/api/collections/c9/items/w-op')).toBe(true));
    const post = m.calls.find((c) => c.method === 'POST' && c.path === '/api/collections');
    expect(post?.body).toMatchObject({ name: 'Summer reads' });
    expect((post?.body as { op_id: string } | undefined)?.op_id).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
  });

  it('shows NAME_TAKEN on the new collection field', async () => {
    api({
      extra: [{ method: 'POST', path: '/api/collections', status: 409, body: problem('NAME_TAKEN', 409) }],
    });
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Add to collection' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('New collection'), 'Favourites');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create and add' }));
    expect(await within(dialog).findByText(/already/i)).toBeInTheDocument();
  });

  it('sets tags by name and removes one', async () => {
    const puts: string[][] = [];
    let current = [tag('t1', 'Isekai')];
    const m = api({
      extra: [
        {
          method: 'GET',
          path: '/api/works/w-op/tags',
          handler: () => ({ body: { work_id: 'w-op', tags: current } }),
        },
        {
          method: 'PUT',
          path: '/api/works/w-op/tags',
          handler: ({ body }: { body: { names: string[] } }) => {
            puts.push(body.names);
            current = body.names.map((n, i) => tag(`x${i}`, n));
            return { body: { work_id: 'w-op', tags: current } };
          },
        },
      ],
    });
    mount();
    expect(await screen.findByText('Isekai')).toBeInTheDocument();
    // reading comes first: the chips and the field wait for "Edit tags"
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Remove tag Isekai' })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Edit tags' }));
    await userEvent.type(screen.getByLabelText('Add a tag'), 'Pirates{Enter}');
    await waitFor(() => expect(puts).toEqual([['Isekai', 'Pirates']]));
    await screen.findByRole('button', { name: 'Remove tag Pirates' });
    await userEvent.click(screen.getByRole('button', { name: 'Remove tag Isekai' }));
    await waitFor(() => expect(puts[1]).toEqual(['Pirates']));
    expect(m.calls.filter((c) => c.method === 'PUT')).toHaveLength(2);
  });

  it('two tags added one right after the other are both kept', async () => {
    const puts: string[][] = [];
    let current = [tag('t1', 'Isekai')];
    let release = () => {};
    const first = new Promise<void>((resolve) => {
      release = resolve;
    });
    api({
      extra: [
        {
          method: 'GET',
          path: '/api/works/w-op/tags',
          handler: () => ({ body: { work_id: 'w-op', tags: current } }),
        },
        {
          method: 'PUT',
          path: '/api/works/w-op/tags',
          wait: first,
          handler: ({ body }: { body: { names: string[] } }) => {
            puts.push(body.names);
            current = body.names.map((n, i) => tag(`x${i}`, n));
            return { body: { work_id: 'w-op', tags: current } };
          },
        },
      ],
    });
    mount();
    await screen.findByText('Isekai');
    await userEvent.click(screen.getByRole('button', { name: 'Edit tags' }));
    await userEvent.type(screen.getByLabelText('Add a tag'), 'Pirates{Enter}');
    await userEvent.type(screen.getByLabelText('Add a tag'), 'Sea{Enter}');
    release();
    await waitFor(() => expect(puts.at(-1)).toEqual(['Isekai', 'Pirates', 'Sea']));
    expect(puts[0]).toEqual(['Isekai', 'Pirates']); // sent in order, never side by side
  });

  it('does not let a tag be added over a list that could not be read', async () => {
    const m = api({
      extra: [
        { method: 'GET', path: '/api/works/w-op/tags', status: 503, body: problem('INTERNAL', 503) },
        { method: 'PUT', path: '/api/works/w-op/tags', body: { work_id: 'w-op', tags: [] } },
      ],
    });
    mount();
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(screen.queryByLabelText('Add a tag')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Add a tag' })).toBeNull();
    expect(m.calls.some((c) => c.method === 'PUT')).toBe(false);
  });

  it('gives the typed tag back when saving it fails', async () => {
    api({
      extra: [{ method: 'PUT', path: '/api/works/w-op/tags', status: 503, body: problem('INTERNAL', 503) }],
    });
    mount();
    await userEvent.click(await screen.findByRole('button', { name: /^(Add a tag|Edit tags)$/ }));
    const field = screen.getByLabelText('Add a tag');
    await userEvent.type(field, 'Pirates{Enter}');
    await waitFor(() => expect(screen.getByLabelText('Add a tag')).toHaveValue('Pirates'));
  });

  it('previews the note and links to the note and annotations screens', async () => {
    api({ note: { work_id: 'w-op', text: 'سطر أول\nسطر ثانٍ', revision: 2, updated_at: at } });
    mount();
    expect(await screen.findByText(/سطر أول/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Edit note' })).toHaveAttribute('href', '/works/w-op/note');
    expect(await screen.findByRole('link', { name: 'Bookmarks and highlights (2)' })).toHaveAttribute(
      'href',
      '/works/w-op/annotations',
    );
  });

  it('offers to write a note when there is none', async () => {
    api();
    mount();
    expect(await screen.findByRole('link', { name: 'Write a note' })).toHaveAttribute(
      'href',
      '/works/w-op/note',
    );
  });

  it('correction saves and the title updates on the page', async () => {
    const m = api({
      extra: [
        {
          method: 'PUT',
          path: '/api/works/w-op/correction',
          handler: ({ body }: { body: object }) => ({ body: { ...noCorrection, ...body, updated_at: at } }),
        },
      ],
    });
    const { queryClient } = mount();
    const spy = vi.spyOn(queryClient, 'invalidateQueries');
    await userEvent.click(await screen.findByRole('button', { name: 'Correct details' }));
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText(/Source title: .*ONE PIECE/)).toBeInTheDocument();
    await userEvent.type(within(dialog).getByLabelText('Title'), 'One Piece');
    await userEvent.selectOptions(within(dialog).getByLabelText('Type'), 'comic');
    await userEvent.click(within(dialog).getByRole('radio', { name: 'Left to right' }));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(m.calls.some((c) => c.method === 'PUT' && c.path.endsWith('/correction'))).toBe(true),
    );
    const put = m.calls.find((c) => c.method === 'PUT' && c.path.endsWith('/correction'));
    expect(put?.body).toEqual({ title: 'One Piece', content_type: 'comic', reading_direction: 'ltr' });
    const invalidated = spy.mock.calls.map((c) => JSON.stringify(c[0]?.queryKey));
    for (const key of [
      ['work', 'w-op'],
      ['shelf'],
      ['progress', 'continue'],
      ['reader'],
      ['collections'],
      ['smart-shelves'],
      ['history'],
    ])
      expect(invalidated).toContain(JSON.stringify(key));
  });

  it("reset uses the source's details", async () => {
    const m = api({
      correction: { ...noCorrection, title: 'ون بيس', updated_at: at },
      extra: [{ method: 'DELETE', path: '/api/works/w-op/correction', status: 204 }],
    });
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Correct details' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(await within(dialog).findByRole('button', { name: "Use the source's details" }));
    await waitFor(() => expect(m.calls.some((c) => c.method === 'DELETE')).toBe(true));
  });

  it.each(['en', 'ar'] as const)('passes axe (%s)', async (language) => {
    api();
    const { container } = mount(language);
    await screen.findByText('Isekai');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('organise strings', () => {
  it('Arabic tags never use the bookmarks word (DESIGN §7)', () => {
    for (const [k, v] of Object.entries(ar))
      if (k.startsWith('organise.tags.')) expect(v, k).not.toContain('علام');
  });
});
