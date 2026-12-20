import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { type MockRoute, mockApi, renderWithProviders } from '../../test';
import { axeViolations } from '../../test/axe';
import { atParam } from '../annotations/anchors';
import { annotationServer, bookmarkRow, highlightRow } from '../annotations/testSupport';
import ReaderRoute from './ReaderRoute';
import { context, manifest, pageList, readerRoutes } from './readerFixtures';

const OP_ID = /^[A-Za-z0-9_-]{8,64}$/;

class FakeImage {
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  decoding = '';
  src = '';
}
beforeEach(() => vi.stubGlobal('Image', FakeImage));
afterEach(() => vi.unstubAllGlobals());

const open = (language: 'ar' | 'en' = 'en', route = '/read/u1') =>
  renderWithProviders(<ReaderRoute />, {
    route,
    path: '/read/:unitId',
    language,
    routes: [{ path: '/works/:id', element: <p>work page</p> }],
  });
const showChrome = () => fireEvent.keyDown(window, { key: 'm' });
const shown = async () => {
  const img = await screen.findByRole('img');
  fireEvent.load(img); // jsdom never loads images: this is "the first page is on screen"
  return img;
};
const alt = async () => (await screen.findByRole('img')).getAttribute('alt');

function pagesApp(seed?: Parameters<typeof annotationServer>[1], ctx = context()) {
  const server = annotationServer('u1', seed);
  const api = mockApi([...readerRoutes({ ctx, pages: pageList(18) }), ...server.routes]);
  return { server, api };
}

/** Wraps the in-memory server so the first create answers 503: the response is lost, the tap is retried. */
function failFirstCreate(server: ReturnType<typeof annotationServer>, path: string): MockRoute[] {
  const real = server.routes.find((r) => r.method === 'POST' && r.path === path) as MockRoute;
  let failed = false;
  const wrapped: MockRoute = {
    ...real,
    handler: (req) => {
      if (failed) return real.handler?.(req) ?? {};
      failed = true;
      server.posted.push({
        kind: path.endsWith('bookmarks') ? 'bookmark' : 'highlight',
        body: req.body as Record<string, unknown>,
      });
      return { status: 503, body: { type: 'about:blank', title: 'down', status: 503, code: 'UNAVAILABLE' } };
    },
  };
  return [wrapped, ...server.routes];
}

describe('reader bookmarks (pages)', () => {
  it('a retried bookmark create reuses the first op id', async () => {
    const server = annotationServer('u1');
    mockApi([
      ...readerRoutes({ ctx: context(), pages: pageList(18) }),
      ...failFirstCreate(server, '/api/units/u1/bookmarks'),
    ]);
    open();
    await shown();
    showChrome();
    await userEvent.click(await screen.findByRole('button', { name: 'Bookmark this page' }));
    await waitFor(() => expect(server.posted).toHaveLength(1));
    await userEvent.click(await screen.findByRole('button', { name: 'Bookmark this page' }));
    await screen.findByRole('button', { name: 'Remove bookmark' });
    expect(server.posted).toHaveLength(2);
    expect(server.posted[1]?.body.op_id).toBe(server.posted[0]?.body.op_id);
  });

  it('a retried page highlight reuses the first op id', async () => {
    const server = annotationServer('u1');
    mockApi([
      ...readerRoutes({ ctx: context(), pages: pageList(18) }),
      ...failFirstCreate(server, '/api/units/u1/highlights'),
    ]);
    open();
    await shown();
    showChrome();
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Highlight this page' }));
    await waitFor(() => expect(server.posted).toHaveLength(1));
    showChrome();
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    await userEvent.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Highlight this page' }),
    );
    await waitFor(() => expect(server.posted).toHaveLength(2));
    expect(server.posted[1]?.body.op_id).toBe(server.posted[0]?.body.op_id);
  });

  it('the set bookmark ribbon is drawn in the chrome accent', async () => {
    pagesApp({ bookmarks: [bookmarkRow('b9', { type: 'pages', page_index: 0, page_count: 18 })] });
    open();
    await shown();
    showChrome();
    const button = await screen.findByRole('button', { name: 'Remove bookmark' });
    // the colour goes on the icon itself, so the button's own text colour cannot win over it
    expect(button.className).toContain('[&_svg]:text-reader-chrome-accent');
    expect(button.className).toContain('[&_svg]:fill-current');
  });

  it('bookmark toggles with one op id per action', async () => {
    const { server } = pagesApp();
    open();
    await shown();
    showChrome();
    await userEvent.click(await screen.findByRole('button', { name: 'Bookmark this page' }));
    const remove = await screen.findByRole('button', { name: 'Remove bookmark' });
    expect(server.posted).toHaveLength(1);
    expect(server.posted[0]?.body.op_id).toMatch(OP_ID);
    expect(server.posted[0]?.body.locator).toEqual({ type: 'pages', page_index: 0, page_count: 18 });
    await userEvent.click(remove);
    await screen.findByRole('button', { name: 'Bookmark this page' });
    expect(server.state.bookmarks).toHaveLength(0);
    await userEvent.click(screen.getByRole('button', { name: 'Bookmark this page' }));
    await screen.findByRole('button', { name: 'Remove bookmark' });
    expect(server.posted).toHaveLength(2);
    expect(server.posted[1]?.body.op_id).not.toBe(server.posted[0]?.body.op_id);
  });

  it('shows the filled state for a page that is already bookmarked', async () => {
    pagesApp({ bookmarks: [bookmarkRow('b9', { type: 'pages', page_index: 0, page_count: 18 })] });
    open();
    await shown();
    showChrome();
    expect(await screen.findByRole('button', { name: 'Remove bookmark' })).toBeInTheDocument();
  });

  it('does not fetch annotations before the first page is shown', async () => {
    const { api } = pagesApp();
    open();
    expect(api.calls.some((c) => c.path === '/api/units/u1/annotations')).toBe(false);
    await screen.findByRole('img');
  });

  it('opens at a bookmark', async () => {
    pagesApp();
    const at = atParam({ type: 'pages', page_index: 5, page_count: 18 });
    open('en', `/read/u1?at=${at}`);
    expect(await alt()).toBe('Page 6 of 18');
  });

  it('jumps to a bookmark chosen in the list', async () => {
    pagesApp({
      bookmarks: [bookmarkRow('b1', { type: 'pages', page_index: 7, page_count: 18 })],
    });
    open();
    await shown();
    showChrome();
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(await within(dialog).findByRole('button', { name: /Page 8 of 18/ }));
    expect(await alt()).toBe('Page 8 of 18');
  });
});

describe('reader highlights (pages)', () => {
  it('page highlight works by keyboard', async () => {
    const { server } = pagesApp();
    open();
    await shown();
    showChrome();
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    const dialog = await screen.findByRole('dialog');
    const button = within(dialog).getByRole('button', { name: 'Highlight this page' });
    button.focus();
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(server.posted).toHaveLength(1));
    expect(server.posted[0]?.kind).toBe('highlight');
    expect(server.posted[0]?.body.op_id).toMatch(OP_ID);
    expect(server.posted[0]?.body.anchor).toEqual({
      type: 'page_region',
      page_index: 0,
      page_count: 18,
      x: 0,
      y: 0,
      w: 1,
      h: 1,
    });
  });

  it('draws a rectangle highlight with a pointer', async () => {
    const real = window.matchMedia;
    vi.stubGlobal('matchMedia', (q: string) => {
      const list = real(q);
      Object.defineProperty(list, 'matches', { value: q === '(pointer: fine)' });
      return list;
    });
    const { server } = pagesApp();
    open();
    await shown();
    showChrome();
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Draw a highlight' }));
    const layer = await screen.findByTestId('region-draw-layer');
    layer.getBoundingClientRect = () =>
      ({ left: 0, top: 0, width: 200, height: 400, right: 200, bottom: 400, x: 0, y: 0 }) as DOMRect;
    fireEvent.pointerDown(layer, { clientX: 50, clientY: 100, pointerId: 1, button: 0 });
    fireEvent.pointerUp(layer, { clientX: 150, clientY: 300, pointerId: 1, button: 0 });
    await waitFor(() => expect(server.posted).toHaveLength(1));
    expect(server.posted[0]?.body.anchor).toMatchObject({
      type: 'page_region',
      x: 0.25,
      y: 0.25,
      w: 0.5,
      h: 0.5,
    });
  });

  it('draws saved regions as outlines over the page', async () => {
    pagesApp({
      highlights: [
        highlightRow('h1', {
          type: 'page_region',
          page_index: 0,
          page_count: 18,
          x: 0.1,
          y: 0.1,
          w: 0.5,
          h: 0.2,
        }),
        highlightRow('h2', { type: 'page_region', page_index: 3, page_count: 18, x: 0, y: 0, w: 1, h: 1 }),
      ],
    });
    open();
    await shown();
    await waitFor(() => expect(document.querySelectorAll('[data-region]')).toHaveLength(1));
  });
});

describe('reader tap zones with annotations present', () => {
  it('tap zones unchanged in rtl and ltr works', async () => {
    pagesApp();
    open('en');
    const img = await screen.findByRole('img');
    fireEvent.click(img, { clientX: 100 });
    expect(await alt()).toBe('Page 2 of 18');
    fireEvent.click(await screen.findByRole('img'), { clientX: 900 });
    expect(await alt()).toBe('Page 1 of 18');
  });

  it('tap zones are the mirror in an LTR work', async () => {
    pagesApp(undefined, context({ reading_direction: 'ltr' }));
    open('ar');
    fireEvent.click(await screen.findByRole('img'), { clientX: 900 });
    expect(await alt()).toBe('صفحة 2 من 18');
  });
});

describe('reader annotations a11y', () => {
  it('axe is green with the chrome and the list open', async () => {
    pagesApp({ bookmarks: [bookmarkRow('b1', { type: 'pages', page_index: 7, page_count: 18 })] });
    const { container } = open();
    await shown();
    showChrome();
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Bookmarks and highlights' }));
    const dialog = await screen.findByRole('dialog');
    await within(dialog).findByText(/Page 8 of 18/);
    expect(await axeViolations(dialog)).toEqual([]);
  });
});

void manifest;
