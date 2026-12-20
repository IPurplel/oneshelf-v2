import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { EpubTextAnchor } from '../../api/types';
import { mockApi, renderWithProviders } from '../../test';
import { annotationServer, bookmarkRow, highlightRow } from '../annotations/testSupport';
import ReaderRoute from './ReaderRoute';
import { context, manifest, readerRoutes } from './readerFixtures';

const OP_ID = /^[A-Za-z0-9_-]{8,64}$/;
const epubCtx = () => context({ kind: 'epub', page_source: null, prev_unit_id: null, next_unit_id: null });

const anchor = (over: Partial<EpubTextAnchor> = {}): EpubTextAnchor => ({
  type: 'epub_text',
  spine_index: 0,
  spine_count: 4,
  start: 6,
  end: 11,
  exact: 'world',
  prefix: 'hello ',
  suffix: ' again',
  sanitizer_version: 1,
  ...over,
});

async function openBook(seed?: Parameters<typeof annotationServer>[1], route = '/read/u1') {
  const server = annotationServer('u1', seed);
  mockApi([
    ...readerRoutes({ ctx: epubCtx() }),
    { method: 'GET', path: '/api/reader/units/u1/book', body: manifest() },
    { method: 'PATCH', path: '/api/me/settings', body: {} },
    ...server.routes,
  ]);
  renderWithProviders(<ReaderRoute />, {
    route,
    path: '/read/:unitId',
    language: 'en',
    routes: [{ path: '/works/:id', element: <p>work page</p> }],
  });
  const frame = (await screen.findByTitle('Book text')) as HTMLIFrameElement;
  const doc = frame.contentDocument as Document;
  doc.open();
  doc.write('<!doctype html><html><head></head><body><p>hello world again</p></body></html>');
  doc.close();
  fireEvent.load(frame);
  // writing the chapter makes jsdom fire its own `load` a moment later: let it pass before the test selects
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 100));
  });
  return { server, frame, doc };
}

function select(doc: Document, from: number, to: number) {
  const text = doc.querySelector('p')?.firstChild as Text;
  const range = doc.createRange();
  range.setStart(text, from);
  range.setEnd(text, to);
  const selection = doc.getSelection();
  selection?.removeAllRanges();
  selection?.addRange(range);
  doc.dispatchEvent(new Event('selectionchange'));
}

describe('EPUB highlights', () => {
  it('highlight from a selection sends the anchor', async () => {
    const { server, doc } = await openBook();
    select(doc, 6, 11);
    await userEvent.click(await screen.findByRole('button', { name: 'Highlight' }));
    await waitFor(() => expect(server.posted).toHaveLength(1));
    expect(server.posted[0]?.body.op_id).toMatch(OP_ID);
    expect(server.posted[0]?.body.anchor).toEqual({
      type: 'epub_text',
      spine_index: 0,
      spine_count: 4,
      start: 6,
      end: 11,
      exact: 'world',
      prefix: 'hello ',
      suffix: ' again',
      sanitizer_version: 1,
    });
    await waitFor(() => expect(doc.querySelector('mark[data-os-highlight]')?.textContent).toBe('world'));
  });

  it('highlight with note sends the note', async () => {
    const { server, doc } = await openBook();
    select(doc, 0, 5);
    await userEvent.click(await screen.findByRole('button', { name: 'Highlight with note' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Note'), 'worth a second look');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(server.posted).toHaveLength(1));
    expect(server.posted[0]?.body.note).toBe('worth a second look');
    expect((server.posted[0]?.body.anchor as EpubTextAnchor | undefined)?.exact).toBe('hello');
  });

  it('draws saved highlights as marks in the open section', async () => {
    const { doc } = await openBook({ highlights: [highlightRow('h1', anchor())] });
    await waitFor(() => expect(doc.querySelector('mark[data-os-highlight="h1"]')?.textContent).toBe('world'));
  });

  it('reanchors by quote when offsets no longer match', async () => {
    const { doc } = await openBook({ highlights: [highlightRow('h1', anchor({ start: 40, end: 45 }))] });
    await waitFor(() => expect(doc.querySelector('mark[data-os-highlight="h1"]')?.textContent).toBe('world'));
  });

  it('lists an unplaceable highlight', async () => {
    const { doc } = await openBook({
      highlights: [highlightRow('h9', anchor({ exact: 'vanished words', start: 2, end: 16 }))],
    });
    fireEvent.keyDown(window, { key: 'm' });
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    const dialog = await screen.findByRole('dialog');
    expect(
      await within(dialog).findByText('Could not place this highlight in the text.'),
    ).toBeInTheDocument();
    expect(doc.querySelectorAll('mark').length).toBe(0);
  });
});

describe('EPUB bookmarks', () => {
  it('bookmarks the current section with one op id', async () => {
    const { server } = await openBook();
    fireEvent.keyDown(window, { key: 'm' });
    await userEvent.click(screen.getByRole('button', { name: 'Bookmark this page' }));
    await screen.findByRole('button', { name: 'Remove bookmark' });
    expect(server.posted[0]?.body.op_id).toMatch(OP_ID);
    expect(server.posted[0]?.body.locator).toEqual({
      type: 'epub',
      spine_index: 0,
      progression: 0,
      spine_count: 4,
    });
  });

  it('opens at a bookmark', async () => {
    const at = encodeURIComponent(
      JSON.stringify({ type: 'epub', spine_index: 2, progression: 0.5, spine_count: 4 }),
    );
    const server = annotationServer('u1');
    mockApi([
      ...readerRoutes({ ctx: epubCtx() }),
      { method: 'GET', path: '/api/reader/units/u1/book', body: manifest() },
      ...server.routes,
    ]);
    renderWithProviders(<ReaderRoute />, {
      route: `/read/u1?at=${at}`,
      path: '/read/:unitId',
      language: 'en',
    });
    const frame = await screen.findByTitle('Book text');
    expect(frame.getAttribute('src')).toBe('/api/reader/units/u1/book/spine/2');
  });

  it('lists bookmarks of the unit', async () => {
    await openBook({
      bookmarks: [bookmarkRow('b1', { type: 'epub', spine_index: 0, progression: 0.5, spine_count: 4 })],
    });
    fireEvent.keyDown(window, { key: 'm' });
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByText('Section 1 · 50%')).toBeInTheDocument();
  });
});
