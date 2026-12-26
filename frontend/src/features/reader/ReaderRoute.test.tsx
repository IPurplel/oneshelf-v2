import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { mockApi, problem, renderWithProviders } from '../../test';
import { axeViolations } from '../../test/axe';
import { annotationServer } from '../annotations/testSupport';
import ReaderRoute from './ReaderRoute';
import {
  readerRoutes as baseRoutes,
  context,
  manifest,
  pageList,
  progress,
  settings,
  unit,
} from './readerFixtures';

/** Reader routes plus the (empty) annotation endpoints the reader asks for once the first page shows. */
const readerRoutes = (opts: Parameters<typeof baseRoutes>[0]) => [
  ...baseRoutes(opts),
  ...annotationServer('u1').routes,
];

const open = (language: 'ar' | 'en' = 'en', route = '/read/u1') =>
  renderWithProviders(<ReaderRoute />, {
    route,
    path: '/read/:unitId',
    language,
    routes: [{ path: '/works/:id', element: <p>work page</p> }],
  });

const pageImg = () => screen.findByRole('img');
const alt = async () => (await pageImg()).getAttribute('alt');
const press = (key: string, init: KeyboardEventInit = {}) => fireEvent.keyDown(window, { key, ...init });

class FakeImage {
  static created: FakeImage[] = [];
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  decoding = '';
  src = '';
  constructor() {
    FakeImage.created.push(this);
  }
}

beforeEach(() => {
  FakeImage.created = [];
  vi.stubGlobal('Image', FakeImage);
});
afterEach(() => vi.unstubAllGlobals());

describe('ReaderRoute: the right reader for each kind', () => {
  it('pages kind shows the page image', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open();
    expect(await alt()).toBe('Page 1 of 18');
  });

  it('epub kind renders a sandboxed iframe with exactly allow-same-origin', async () => {
    const ctx = context({ kind: 'epub', page_source: null });
    mockApi([
      ...readerRoutes({ ctx }),
      { method: 'GET', path: '/api/reader/units/u1/book', body: manifest() },
    ]);
    open('ar');
    const frame = await screen.findByTitle('نص الكتاب');
    expect(frame.getAttribute('sandbox')).toBe('allow-same-origin');
    expect(frame.getAttribute('src')).toBe('/api/reader/units/u1/book/spine/0');
  });

  it('external kind shows the notice with the publisher link', async () => {
    const ctx = context({
      kind: 'external',
      page_source: null,
      unit: { ...unit('u1', '12'), availability: 'external', external_url: 'https://publisher.example/ch12' },
    });
    mockApi(readerRoutes({ ctx }));
    open();
    expect(await screen.findByText('This chapter is only on the publisher’s site.')).toBeInTheDocument();
    const link = screen.getByRole('link', { name: 'Open on the publisher’s site' });
    expect(link).toHaveAttribute('href', 'https://publisher.example/ch12');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('unavailable kind shows a notice and a way back', async () => {
    const ctx = context({ kind: 'unavailable', page_source: null });
    mockApi([
      ...readerRoutes({ ctx }),
      { method: 'GET', path: '/api/sources', body: { items: [{ id: ctx.track.source_id }] } },
    ]);
    open();
    expect(
      await screen.findByText("This chapter isn't available from the source right now."),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Back to the work' })).toHaveAttribute('href', '/works/w1');
  });

  it('an unavailable unit of a source that was removed from the app says that instead', async () => {
    mockApi([
      ...readerRoutes({ ctx: context({ kind: 'unavailable', page_source: null }) }),
      { method: 'GET', path: '/api/sources', body: { items: [] } },
    ]);
    open();
    expect(
      await screen.findByText(
        /^This work's source was removed from OneShelf, and this part wasn't downloaded/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("This chapter isn't available from the source right now.")).toBeNull();
    expect(screen.getByRole('link', { name: 'Back to the work' })).toHaveAttribute('href', '/works/w1');
  });

  it('a failing context shows an error with retry, not raw text', async () => {
    mockApi([
      {
        method: 'GET',
        path: '/api/reader/units/u1',
        status: 404,
        body: { type: '', title: '', status: 404, code: 'NOT_FOUND', detail: 'raw server text' },
      },
    ]);
    open();
    expect(await screen.findByRole('alert')).toHaveTextContent("We couldn't find that");
    expect(screen.queryByText(/raw server text/)).toBeNull();
  });
});

describe('PagesReader', () => {
  it('restores the saved page', async () => {
    mockApi(
      readerRoutes({
        pages: pageList(18),
        progress: progress({
          state: 'partial',
          revision: 3,
          locator: { type: 'pages', page_index: 5, page_count: 18 },
        }),
      }),
    );
    open();
    expect(await alt()).toBe('Page 6 of 18');
  });

  it('renders the first page while progress is still pending', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    const impl = (
      globalThis.fetch as unknown as { getMockImplementation(): typeof fetch }
    ).getMockImplementation();
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
      return url.includes('/api/progress/') ? new Promise(() => {}) : impl(input, init);
    });
    open();
    expect(await alt()).toBe('Page 1 of 18');
  });

  it('requests the current page first with hint=view at high priority, then only 3 near preloads', async () => {
    mockApi(readerRoutes({ pages: pageList(40) }));
    open();
    const img = await pageImg();
    expect(img.getAttribute('src')).toContain('/pages/0?v=a1b2c3.data&hint=view');
    expect(img.getAttribute('fetchpriority')).toBe('high');
    expect(img.getAttribute('decoding')).toBe('async');
    expect(FakeImage.created).toHaveLength(0);
    fireEvent.load(img);
    expect(FakeImage.created.map((i) => i.src)).toEqual([
      '/api/reader/units/u1/pages/1?v=a1b2c3.data&hint=near',
      '/api/reader/units/u1/pages/2?v=a1b2c3.data&hint=near',
      '/api/reader/units/u1/pages/3?v=a1b2c3.data&hint=near',
    ]);
  });

  it('keys follow the work direction: RTL ← is next, LTR → is next', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open('en');
    await pageImg();
    press('ArrowLeft');
    expect(await alt()).toBe('Page 2 of 18');
    press('ArrowRight');
    expect(await alt()).toBe('Page 1 of 18');
  });

  it('LTR work in an Arabic UI: → is next, ← is previous', async () => {
    const ctx = context({ reading_direction: 'ltr' });
    mockApi(readerRoutes({ ctx, pages: pageList(18) }));
    open('ar');
    await pageImg();
    press('ArrowRight');
    expect(await alt()).toBe('صفحة 2 من 18');
    press('ArrowLeft');
    expect(await alt()).toBe('صفحة 1 من 18');
  });

  it('Space and PageDown go next, Shift+Space and PageUp previous, Home and End jump', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open();
    await pageImg();
    press(' ');
    press('PageDown');
    expect(await alt()).toBe('Page 3 of 18');
    press(' ', { shiftKey: true });
    press('PageUp');
    expect(await alt()).toBe('Page 1 of 18');
    press('End');
    expect(await alt()).toBe('Page 18 of 18');
    press('Home');
    expect(await alt()).toBe('Page 1 of 18');
  });

  it('tap zones in an RTL work (English UI): left third next, right third previous, middle toggles chrome', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open('en');
    const img = await pageImg();
    fireEvent.click(img, { clientX: 100 });
    expect(await alt()).toBe('Page 2 of 18');
    fireEvent.click(await pageImg(), { clientX: 900 });
    expect(await alt()).toBe('Page 1 of 18');
    const chrome = screen.getByRole('banner');
    expect(chrome).toHaveAttribute('data-visible', 'false');
    fireEvent.click(await pageImg(), { clientX: 512 });
    expect(chrome).toHaveAttribute('data-visible', 'true');
  });

  it('tap zones in an LTR work (Arabic UI) are the mirror', async () => {
    mockApi(readerRoutes({ ctx: context({ reading_direction: 'ltr' }), pages: pageList(18) }));
    open('ar');
    fireEvent.click(await pageImg(), { clientX: 900 });
    expect(await alt()).toBe('صفحة 2 من 18');
    fireEvent.click(await pageImg(), { clientX: 100 });
    expect(await alt()).toBe('صفحة 1 من 18');
  });

  it('swipe: RTL left-to-right is next, LTR right-to-left is next', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open('en');
    const img = await pageImg();
    fireEvent.pointerDown(img, { clientX: 100, clientY: 300, pointerType: 'touch' });
    fireEvent.pointerUp(img, { clientX: 260, clientY: 304, pointerType: 'touch' });
    expect(await alt()).toBe('Page 2 of 18');
  });

  it('swipe in an LTR work moves right-to-left for next', async () => {
    mockApi(readerRoutes({ ctx: context({ reading_direction: 'ltr' }), pages: pageList(18) }));
    open('ar');
    const img = await pageImg();
    fireEvent.pointerDown(img, { clientX: 260, clientY: 300, pointerType: 'touch' });
    fireEvent.pointerUp(img, { clientX: 100, clientY: 304, pointerType: 'touch' });
    expect(await alt()).toBe('صفحة 2 من 18');
  });

  it('the counter is isolated and uses Western digits in Arabic', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open('ar');
    await pageImg();
    const counter = within(screen.getByRole('contentinfo', { hidden: true })).getByText('صفحة 1 من 18');
    expect(counter.tagName).toBe('BDI');
  });

  it('the scrubber is labelled, has value text and follows the work direction', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open('en');
    await pageImg();
    const slider = screen.getByRole('slider', { name: 'Page' });
    expect(slider).toHaveAttribute('aria-valuetext', 'Page 1 of 18');
    expect(slider).toHaveAttribute('dir', 'rtl');
    fireEvent.keyDown(slider, { key: 'ArrowLeft' });
    expect(await alt()).toBe('Page 2 of 18');
  });

  it('an LTR work gives an LTR scrubber even in an Arabic UI', async () => {
    mockApi(readerRoutes({ ctx: context({ reading_direction: 'ltr' }), pages: pageList(18) }));
    open('ar');
    await pageImg();
    expect(screen.getByRole('slider', { name: 'الصفحة' })).toHaveAttribute('dir', 'ltr');
  });

  it('long strip mounts a bounded window of pages and ignores turn zones', async () => {
    mockApi(
      readerRoutes({
        ctx: context({ reading_direction: 'vertical' }),
        pages: pageList(60),
        settings: settings({
          reader_pages: { mode: 'vertical', direction: 'auto', fit: 'width', spread: 'auto' },
        }),
      }),
    );
    const { container } = open('en');
    await waitFor(() => expect(container.querySelectorAll('[data-strip-index]').length).toBeGreaterThan(0));
    expect(container.querySelectorAll('[data-strip-index]').length).toBeLessThanOrEqual(10);
    expect(container.querySelectorAll('img').length).toBeLessThanOrEqual(10);
    const first = container.querySelector('[data-strip-index="0"]') as HTMLElement;
    fireEvent.click(first, { clientX: 100 });
    expect(container.querySelector('[data-strip-index="0"]')).not.toBeNull();
    expect(screen.getByRole('banner')).toHaveAttribute('data-visible', 'false');
  });

  it('end of chapter shows the card, prefetches the next unit, and Next opens it in place', async () => {
    const api = mockApi([
      ...readerRoutes({ pages: pageList(2) }),
      { method: 'GET', path: '/api/reader/units/u2', body: context({ unit: unit('u2', '13', 'ظل الحبر') }) },
      { method: 'GET', path: '/api/reader/units/u2/pages', body: pageList(2, null, 'u2') },
      { method: 'GET', path: '/api/progress/units/u2', body: progress({ unit_id: 'u2' }) },
      { method: 'PUT', path: '/api/progress/units/u1', body: progress({ revision: 1 }) },
    ]);
    const { router } = open('en');
    await pageImg();
    press('ArrowLeft');
    press('ArrowLeft');
    expect(await screen.findByRole('heading', { name: 'End of chapter 12' })).toBeInTheDocument();
    await waitFor(() => expect(api.calls.some((c) => c.path === '/api/reader/units/u2/pages')).toBe(true));
    await waitFor(() =>
      expect(
        within(screen.getByRole('region', { name: 'End of chapter 12' })).getByRole('button', {
          name: 'Next chapter',
        }),
      ).toHaveAccessibleDescription('Ch. 13 · ظل الحبر'),
    );
    // MangaDex's API policy: credit MangaDex and the scanlation group wherever chapters are read
    expect(
      within(screen.getByRole('region', { name: 'End of chapter 12' })).getByText('From MangaDex · Group A'),
    ).toBeInTheDocument();
    const next = within(screen.getByRole('region', { name: 'End of chapter 12' })).getByRole('button', {
      name: 'Next chapter',
    });
    await waitFor(() => expect(document.activeElement).toBe(next));
    await userEvent.click(next);
    await waitFor(() => expect(router.state.location.pathname).toBe('/read/u2'));
  });

  it('after the last chapter the card offers to follow the work', async () => {
    const api = mockApi([
      ...readerRoutes({ ctx: context({ next_unit_id: null }), pages: pageList(1) }),
      {
        method: 'GET',
        path: '/api/works/w1/follows',
        body: {
          work_id: 'w1',
          tracks: [
            {
              track_id: context().track.id,
              source_id: 'mangadex',
              language: 'en',
              followable: true,
              following: null,
              new_unit_ids: [],
            },
          ],
        },
      },
      { method: 'PUT', path: `/api/follows/${context().track.id}`, body: {} },
      { method: 'PUT', path: '/api/progress/units/u1', body: progress({ revision: 1 }) },
    ]);
    open('en');
    await pageImg();
    press('ArrowLeft');
    await userEvent.click(await screen.findByRole('button', { name: 'Follow for new chapters' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.path.startsWith('/api/follows/'))?.body).toEqual({
        notify: true,
        download_new: false,
      }),
    );
  });

  it('Mark as read posts and confirms in place, with no toast', async () => {
    const api = mockApi([
      ...readerRoutes({ pages: pageList(1) }),
      { method: 'GET', path: '/api/reader/units/u2', body: context({ unit: unit('u2', '13') }) },
      { method: 'GET', path: '/api/reader/units/u2/pages', body: pageList(1, null, 'u2') },
      { method: 'PUT', path: '/api/progress/units/u1', body: progress({ revision: 1 }) },
      { method: 'POST', path: '/api/progress/units/u1/read', body: progress({ state: 'read', revision: 2 }) },
    ]);
    open('en');
    await pageImg();
    press('ArrowLeft');
    await userEvent.click(await screen.findByRole('button', { name: 'Mark as read', hidden: true }));
    expect(await screen.findByRole('button', { name: 'Marked as read', hidden: true })).toBeDisabled();
    expect(api.calls.find((c) => c.path.endsWith('/read'))?.body).toEqual({ read: true });
  });

  it('choosing Auto for the mode patches E12 with auto, and the sheet shows the stored value', async () => {
    const api = mockApi([
      ...readerRoutes({
        pages: pageList(18),
        settings: settings({
          reader_pages: { mode: 'vertical', direction: 'auto', fit: 'width', spread: 'auto' },
        }),
      }),
      { method: 'PATCH', path: '/api/me/settings', body: settings() },
    ]);
    open('en');
    await waitFor(() => expect(document.querySelector('[data-strip-index]')).not.toBeNull());
    press('m');
    await userEvent.click(screen.getByRole('button', { name: 'Reading settings' }));
    const mode = within(await screen.findByRole('radiogroup', { name: 'Mode' }));
    expect(mode.getByRole('radio', { name: 'Long strip' })).toBeChecked();
    await userEvent.click(mode.getByRole('radio', { name: 'Auto' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ reader_pages: { mode: 'auto' } }),
    );
    const fit = within(screen.getByRole('radiogroup', { name: 'Fit' }));
    await userEvent.click(fit.getByRole('radio', { name: 'Auto' }));
    await waitFor(() =>
      expect(api.calls.filter((c) => c.method === 'PATCH').map((c) => c.body)).toContainEqual({
        reader_pages: { fit: 'auto' },
      }),
    );
  });

  it('a fit-to-width page is centred on the block axis when it is shorter than the viewport', async () => {
    mockApi(
      readerRoutes({
        pages: pageList(18),
        settings: settings({
          reader_pages: { mode: 'paged', direction: 'auto', fit: 'width', spread: 'auto' },
        }),
      }),
    );
    open('en');
    const img = await pageImg();
    const stage = img.closest('.reader-touch-paged') as HTMLElement;
    expect(stage).toHaveClass('flex', 'flex-col');
    expect(img.closest('.my-auto')).not.toBeNull();
  });

  it('a profile with mode and fit on auto shows Auto selected in both', async () => {
    mockApi(
      readerRoutes({
        pages: pageList(18),
        settings: settings({
          reader_pages: { mode: 'auto', direction: 'auto', fit: 'auto', spread: 'auto' },
        }),
      }),
    );
    open('en');
    await pageImg();
    press('m');
    await userEvent.click(screen.getByRole('button', { name: 'Reading settings' }));
    for (const group of ['Mode', 'Fit']) {
      const radios = within(await screen.findByRole('radiogroup', { name: group }));
      expect(radios.getByRole('radio', { name: 'Auto' })).toBeChecked();
    }
  });

  it('a direction choice applies to this session only: nothing is patched and the reader flips', async () => {
    const api = mockApi([
      ...readerRoutes({ pages: pageList(18) }),
      { method: 'PATCH', path: '/api/me/settings', body: settings() },
    ]);
    open('en');
    await pageImg();
    press('m');
    await userEvent.click(screen.getByRole('button', { name: 'Reading settings' }));
    await userEvent.click(await screen.findByRole('radio', { name: 'Left to right' }));
    // the sheet has a phone header close (lg:hidden) and the footer close; jsdom sees both
    await userEvent.click(screen.getAllByRole('button', { name: 'Close' }).at(-1) as HTMLElement);
    press('ArrowRight', {});
    await waitFor(async () => expect(await alt()).toBe('Page 2 of 18'));
    expect(api.calls.some((c) => c.method === 'PATCH')).toBe(false);
  });

  it('a page that fails shows an inline retry that requests it again', async () => {
    const api = mockApi([
      ...readerRoutes({ pages: pageList(18) }),
      {
        method: 'GET',
        path: '/api/reader/units/u1/pages/0',
        status: 503,
        body: problem('SOURCE_UNAVAILABLE', 503),
      },
    ]);
    open('en');
    fireEvent.error(await pageImg());
    expect(await screen.findByText("This page didn't load.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect((await pageImg()).getAttribute('src')).toContain('hint=view&r=1');
    // asked why once, and not again for the retry
    expect(api.calls.filter((c) => c.path.endsWith('/pages/0'))).toHaveLength(1);
  });

  it('page turns and chrome use no transition classes on the page itself', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    const { container } = open('en');
    const img = await pageImg();
    expect(img.className).not.toMatch(/transition|animate/);
    expect(img.parentElement?.className ?? '').not.toMatch(/transition|animate/);
    expect(container.querySelector('.reader-chrome')).not.toBeNull();
  });

  it('hidden chrome is inert and a "show controls" button reveals it', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open('en');
    await pageImg();
    expect(screen.getByRole('banner')).toHaveAttribute('inert');
    await userEvent.click(screen.getByRole('button', { name: 'Show controls' }));
    expect(screen.getByRole('banner')).not.toHaveAttribute('inert');
  });

  it('the bars go away when the end card opens, so that they do not cover it', async () => {
    mockApi([
      { method: 'GET', path: '/api/reader/units/u2', body: context({ unit: unit('u2', '13', 'ظل الحبر') }) },
      { method: 'GET', path: '/api/reader/units/u2/pages', body: pageList(2, null, 'u2') },
      { method: 'GET', path: '/api/progress/units/u2', body: progress({ unit_id: 'u2' }) },
      ...readerRoutes({ pages: pageList(2) }),
      { method: 'PUT', path: '/api/progress/units/u1', body: progress({ revision: 1 }) },
    ]);
    open('en');
    await pageImg();
    press('ArrowLeft');
    await userEvent.click(screen.getByRole('button', { name: 'Show controls' }));
    expect(screen.getByRole('banner')).not.toHaveAttribute('inert');
    press('ArrowLeft');
    expect(await screen.findByRole('heading', { name: 'End of chapter 12' })).toBeInTheDocument();
    expect(screen.getByRole('banner')).toHaveAttribute('inert');
  });
});

describe('progress conflict', () => {
  const server = progress({
    state: 'partial',
    revision: 5,
    locator: { type: 'pages', page_index: 9, page_count: 18 },
    client_id: 'other-device',
    client_label: 'Phone',
    updated_at: new Date(Date.now() - 5 * 60_000).toISOString(),
  });
  const mine = progress({
    state: 'partial',
    revision: 2,
    locator: { type: 'pages', page_index: 2, page_count: 18 },
    fraction: 0.17,
  });

  async function openWithNewerServer() {
    let served = mine;
    const api = mockApi([
      ...readerRoutes({ pages: pageList(18) }).filter((r) => !String(r.path).includes('/progress/')),
      { method: 'GET', path: '/api/progress/units/u1', handler: () => ({ body: served }) },
      { method: 'PUT', path: '/api/progress/units/u1', body: progress({ revision: 6 }) },
    ]);
    open('en');
    expect(await alt()).toBe('Page 3 of 18');
    fireEvent.load(await pageImg());
    served = server;
    fireEvent(window, new Event('focus'));
    return api;
  }

  it('a newer revision with a different place on focus shows the dialog after the first page', async () => {
    await openWithNewerServer();
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveAccessibleDescription(/You reached page 10 on your phone/);
    expect(await axeViolations(dialog)).toEqual([]);
  });

  it('Go there jumps to the other device’s page', async () => {
    await openWithNewerServer();
    await userEvent.click(await screen.findByRole('button', { name: 'Go there' }));
    expect(await alt()).toBe('Page 10 of 18');
  });

  it('Stay here re-sends this place with the server revision', async () => {
    const api = await openWithNewerServer();
    await userEvent.click(await screen.findByRole('button', { name: 'Stay here' }));
    await waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toMatchObject({
      base_revision: 5,
      locator: { type: 'pages', page_index: 2, page_count: 18 },
    });
  });

  it('no dialog when the other device is at the same place', async () => {
    let served = mine;
    mockApi([
      ...readerRoutes({ pages: pageList(18) }).filter((r) => !String(r.path).includes('/progress/')),
      { method: 'GET', path: '/api/progress/units/u1', handler: () => ({ body: served }) },
    ]);
    open('en');
    fireEvent.load(await pageImg());
    served = { ...server, locator: mine.locator };
    fireEvent(window, new Event('focus'));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('PDF', () => {
  const pdfCtx = () => context({ page_source: 'pdf', prev_unit_id: null, next_unit_id: null });

  it('shows the preparing line with a percentage, then the pages', async () => {
    let calls = 0;
    mockApi([
      ...readerRoutes({ ctx: pdfCtx() }),
      {
        method: 'GET',
        path: '/api/reader/units/u1/pages',
        handler: () =>
          ++calls === 1
            ? {
                status: 202,
                body: { status: 'preparing', received_bytes: 5_000_000, total_bytes: 10_000_000 },
              }
            : { body: pageList(12, 0.75) },
      },
    ]);
    open('ar');
    const bar = await screen.findByRole('progressbar');
    expect(bar).toHaveAttribute('aria-valuenow', '50');
    expect(screen.getByRole('status').textContent).toMatch(/نجهّز الكتاب… .*50.*\(.* من .*\)/);
    expect(await screen.findByRole('img', {}, { timeout: 4000 })).toHaveAttribute('alt', 'صفحة 1 من 12');
  });

  it('an indeterminate line when the size is unknown', async () => {
    mockApi([
      ...readerRoutes({ ctx: pdfCtx() }),
      {
        method: 'GET',
        path: '/api/reader/units/u1/pages',
        status: 202,
        body: { status: 'preparing', received_bytes: 2048, total_bytes: null },
      },
    ]);
    open('en');
    const bar = await screen.findByRole('progressbar');
    expect(bar).not.toHaveAttribute('aria-valuenow');
    expect(screen.getByRole('status')).toHaveTextContent('Preparing the book…');
  });

  it.each([
    ['ar', 'قد يطول أول فتح لكتاب كبير، وبعده يفتح فورًا. يمكنك الخروج، والتنزيل يكمل وحده.'],
    [
      'en',
      'The first open of a large book can take a while; after that it opens at once. You can leave, the download carries on.',
    ],
  ] as const)(
    'after a few seconds of waiting a note says why and that leaving is fine (%s)',
    async (lang, note) => {
      mockApi([
        ...readerRoutes({ ctx: pdfCtx() }),
        {
          method: 'GET',
          path: '/api/reader/units/u1/pages',
          status: 202,
          body: { status: 'preparing', received_bytes: 5_000_000, total_bytes: 400_000_000 },
        },
      ]);
      open(lang);
      await screen.findByRole('progressbar');
      expect(screen.queryByText(note)).toBeNull(); // a quick book never shows it
      const el = await screen.findByText(note, {}, { timeout: 6000 });
      expect(screen.getByRole('status')).not.toContainElement(el); // not read out again with every percent
    },
    10_000,
  );

  it('fit defaults to the whole page, and with fit width the aspect box does not change when the image loads', async () => {
    mockApi(readerRoutes({ ctx: pdfCtx(), pages: pageList(12, 0.75) }));
    const first = open('en');
    const img = await pageImg();
    expect(img.parentElement?.className).toContain('size-full');
    first.unmount();

    mockApi(
      readerRoutes({
        ctx: pdfCtx(),
        pages: pageList(12, 0.75),
        settings: settings({
          reader_pages: { mode: 'paged', direction: 'auto', fit: 'original', spread: 'auto' },
        }),
      }),
    );
    open('en');
    const box = (await pageImg()).parentElement as HTMLElement;
    const before = box.getAttribute('style');
    expect(before).toContain('aspect-ratio: 0.75');
    fireEvent.load(box.querySelector('img') as HTMLImageElement);
    expect(box.getAttribute('style')).toBe(before);
  });

  it('book chrome has no chapter buttons when there are no neighbours', async () => {
    mockApi(readerRoutes({ ctx: pdfCtx(), pages: pageList(12, 0.75) }));
    open('en');
    await pageImg();
    expect(screen.queryByRole('button', { name: 'Next chapter' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Previous chapter' })).toBeNull();
  });
});

describe('accessibility', () => {
  it('chrome and the settings sheet are axe-clean', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    const { container } = open('en');
    await pageImg();
    press('m');
    expect(await axeViolations(container)).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Reading settings' }));
    const dialog = await screen.findByRole('dialog');
    expect(await axeViolations(dialog)).toEqual([]);
  });

  it('announces page changes in one polite live region', async () => {
    mockApi(readerRoutes({ pages: pageList(18) }));
    open('en');
    await pageImg();
    const live = document.querySelector('[aria-live="polite"]') as HTMLElement;
    await waitFor(() => expect(live).toHaveTextContent('Page 1 of 18'));
  });
});

describe('two pages side by side', () => {
  const auto = settings({
    reader_pages: { mode: 'paged', direction: 'auto', fit: 'height', spread: 'auto' },
  });
  const alts = async () => {
    await screen.findAllByRole('img');
    return screen.getAllByRole('img').map((x) => x.getAttribute('alt'));
  };

  it('auto on a wide screen: the cover alone, then pairs, turned together and back', async () => {
    mockApi(readerRoutes({ pages: pageList(18), settings: auto }));
    open();
    expect(await alts()).toEqual(['Page 1 of 18']);
    press(' ');
    expect(await alts()).toEqual(['Page 2 of 18', 'Page 3 of 18']);
    press(' ');
    expect(await alts()).toEqual(['Page 4 of 18', 'Page 5 of 18']);
    expect(screen.getByText('Page 4–5 of 18', { selector: 'footer bdi' })).toBeInTheDocument();
    press('PageUp');
    expect(await alts()).toEqual(['Page 2 of 18', 'Page 3 of 18']);
  });

  it('a page drawn across both sides is shown alone once its size is known', async () => {
    mockApi(readerRoutes({ pages: pageList(18), settings: auto }));
    open();
    await alts();
    press(' ');
    await alts();
    const second = screen.getAllByRole('img')[1] as HTMLImageElement;
    Object.defineProperty(second, 'naturalWidth', { value: 1600 });
    Object.defineProperty(second, 'naturalHeight', { value: 1100 });
    fireEvent.load(second);
    expect(await alts()).toEqual(['Page 2 of 18']);
    press(' ');
    expect(await alts()).toEqual(['Page 3 of 18']);
    press(' ');
    expect(await alts()).toEqual(['Page 4 of 18', 'Page 5 of 18']);
  });

  it('restores inside a pair, and saves the first page with the share read of both', async () => {
    const api = mockApi(
      readerRoutes({
        pages: pageList(18),
        settings: auto,
        progress: progress({
          state: 'partial',
          revision: 3,
          locator: { type: 'pages', page_index: 6, page_count: 18 },
        }),
      }),
    );
    open();
    expect(await alts()).toEqual(['Page 6 of 18', 'Page 7 of 18']);
    press(' ');
    await waitFor(
      () => {
        const put = api.calls.find((c) => c.method === 'PUT' && c.path.startsWith('/api/progress/units/'));
        expect(put?.body).toMatchObject({ locator: { page_index: 7, page_count: 18 }, fraction: 9 / 18 });
      },
      { timeout: 3000 },
    );
  });
});

describe('reading a finished chapter again', () => {
  const again = (fraction: number) =>
    readerRoutes({
      pages: pageList(18),
      progress: progress({
        state: 'read',
        fraction,
        revision: 3,
        locator: { type: 'pages', page_index: 9, page_count: 18 },
      }),
    });

  it('goes on from where the second reading is', async () => {
    mockApi(again(10 / 18));
    open();
    await waitFor(async () => expect(await alt()).toBe('Page 10 of 18'));
  });

  it('starts at the first page when the last reading reached the end', async () => {
    mockApi(again(1));
    open();
    await pageImg();
    await new Promise((r) => setTimeout(r, 50));
    expect(await alt()).toBe('Page 1 of 18');
  });
});

it('switching to the strip opens it at the page on screen', async () => {
  Element.prototype.scrollIntoView ??= () => {};
  mockApi([
    ...readerRoutes({ pages: pageList(18) }),
    { method: 'PATCH', path: '/api/me/settings', body: settings() },
  ]);
  open();
  await pageImg();
  for (let i = 0; i < 6; i++) press(' ');
  expect(await alt()).toBe('Page 7 of 18');
  await userEvent.click(screen.getByRole('button', { name: 'Reading settings', hidden: true }));
  await userEvent.click(within(screen.getByRole('dialog')).getByRole('radio', { name: 'Long strip' }));
  await waitFor(() => expect(document.querySelector('[data-strip-index="6"] img')).not.toBeNull());
  expect(document.querySelector('[data-strip-index="0"]')).toBeNull();
});

describe('auto mode and unlabelled webtoons (3asq UnOrdinary: no type, pages 1080x62576)', () => {
  const rtl = context({ reading_direction: 'rtl' });
  const autoMode = settings({
    reader_pages: { mode: 'auto', direction: 'auto', fit: 'auto', spread: 'single' },
  });
  it('opens as a strip when the server already knows the pages are tall', async () => {
    Element.prototype.scrollIntoView ??= () => {};
    mockApi(readerRoutes({ ctx: rtl, settings: autoMode, pages: pageList(4, 1080 / 62576) }));
    open();
    await waitFor(() => expect(document.querySelector('[data-strip-index]')).not.toBeNull());
  });

  it('switches to a strip once the first page loads and turns out to be a tall strip', async () => {
    Element.prototype.scrollIntoView ??= () => {};
    mockApi(readerRoutes({ ctx: rtl, settings: autoMode, pages: pageList(4) }));
    open();
    await pageImg();
    expect(document.querySelector('[data-strip-index]')).toBeNull();
    const img = screen.getAllByRole('img')[0] as HTMLImageElement;
    Object.defineProperty(img, 'naturalWidth', { value: 1080 });
    Object.defineProperty(img, 'naturalHeight', { value: 62576 });
    fireEvent.load(img);
    await waitFor(() => expect(document.querySelector('[data-strip-index]')).not.toBeNull());
  });

  it('keeps ordinary manga pages paged', async () => {
    mockApi(readerRoutes({ ctx: rtl, settings: autoMode, pages: pageList(4, 2 / 3) }));
    open();
    await pageImg();
    expect(document.querySelector('[data-strip-index]')).toBeNull();
  });
});

describe('the place inside a tall strip page', () => {
  const SCREEN = 800;
  const TALL = 20_000;
  let scrollTop = 0;
  let ends: (() => void)[] = [];
  beforeEach(() => {
    scrollTop = 0;
    ends = [];
    vi.stubGlobal(
      'IntersectionObserver',
      class {
        constructor(private cb: (entries: { isIntersecting: boolean }[]) => void) {}
        observe() {
          ends.push(() => this.cb([{ isIntersecting: true }]));
        }
        unobserve() {}
        disconnect() {}
      },
    );
    // one page is on screen at a time: page 0 is TALL px high and scrolls under an 800 px screen
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      const i = this.getAttribute('data-strip-index');
      const top = i === null ? 0 : Number(i) * TALL - scrollTop;
      const height = i === null ? SCREEN : TALL;
      return { top, height, bottom: top + height, left: 0, right: 400, width: 400, x: 0, y: top } as DOMRect;
    });
    Element.prototype.scrollIntoView = function (this: Element) {
      scrollTop = Number(this.getAttribute('data-strip-index')) * TALL;
    };
    vi.spyOn(Element.prototype, 'scrollTop', 'get').mockImplementation(() => scrollTop);
    vi.spyOn(Element.prototype, 'scrollTop', 'set').mockImplementation((v) => {
      scrollTop = v;
    });
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const saved = (offset: number) =>
    progress({
      state: 'partial',
      revision: 4,
      fraction: 0.2,
      locator: { type: 'pages', page_index: 1, page_count: 3, offset },
    });
  const strip = context({ reading_direction: 'vertical', next_unit_id: null });
  const auto = settings({
    reader_pages: { mode: 'auto', direction: 'auto', fit: 'auto', spread: 'single' },
  });

  it('opens where the reader stopped, not at the top of the page', async () => {
    mockApi(readerRoutes({ ctx: strip, settings: auto, pages: pageList(3, 1 / 50), progress: saved(0.5) }));
    open();
    await waitFor(() => expect(scrollTop).toBe(TALL * 1.5));
  });

  it('stays on the saved page while the pages above it load, until the reader scrolls', async () => {
    mockApi(readerRoutes({ ctx: strip, settings: auto, pages: pageList(3), progress: saved(0) }));
    open();
    await waitFor(() => expect(scrollTop).toBe(TALL));
    const above = document.querySelector('[data-strip-index="0"]') as HTMLElement;
    const box = above.closest('.overflow-y-auto') as HTMLElement;
    const load = (i: number, height: number) => {
      const img = document.querySelector(`[data-strip-index="${i}"] img`) as HTMLImageElement;
      Object.defineProperty(img, 'naturalWidth', { value: 1080, configurable: true });
      Object.defineProperty(img, 'naturalHeight', { value: height, configurable: true });
      fireEvent.load(img);
    };
    scrollTop = 500; // the page above grew and pushed the saved page down
    load(1, 20_000);
    expect(scrollTop).toBe(TALL);
    fireEvent.touchStart(box);
    scrollTop = 700;
    load(1, 30_000);
    expect(scrollTop).toBe(700);
  });

  it('keeps the place when the pages turn out to be a strip only after loading', async () => {
    const rtl = context({ reading_direction: 'rtl' });
    mockApi(readerRoutes({ ctx: rtl, settings: auto, pages: pageList(3), progress: saved(0.5) }));
    open();
    await waitFor(async () => expect(await alt()).toBe('Page 2 of 3'));
    const img = (await pageImg()) as HTMLImageElement;
    Object.defineProperty(img, 'naturalWidth', { value: 1080 });
    Object.defineProperty(img, 'naturalHeight', { value: 62_576 });
    fireEvent.load(img);
    await waitFor(() => expect(document.querySelector('[data-strip-index]')).not.toBeNull());
    expect(scrollTop).toBe(TALL * 1.5);
  });

  it('saves how far down the page the reader is, and nothing on open', async () => {
    const api = mockApi(readerRoutes({ ctx: strip, settings: auto, pages: pageList(3, 1 / 50) }));
    const view = open();
    await waitFor(() => expect(document.querySelector('[data-strip-index]')).not.toBeNull());
    const box = document.querySelector('[data-strip-index]')?.closest('.overflow-y-auto') as HTMLElement;
    fireEvent.touchStart(box);
    scrollTop = TALL * 0.25;
    fireEvent.scroll(box);
    await new Promise((r) => requestAnimationFrame(() => r(null)));
    expect(api.calls.filter((c) => c.method === 'PUT')).toHaveLength(0);
    view.unmount();
    await waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    const body = api.calls.find((c) => c.method === 'PUT')?.body as { locator: unknown; fraction: number };
    expect(body.locator).toEqual({ type: 'pages', page_index: 0, page_count: 3, offset: 0.25 });
    expect(body.fraction).toBeCloseTo(0.25 / 3);
  });

  it('does not finish a chapter whose last page has not loaded yet', async () => {
    mockApi(readerRoutes({ ctx: strip, settings: auto, pages: pageList(1) }));
    open();
    await waitFor(() => expect(document.querySelector('[data-strip-index] img')).not.toBeNull());
    act(() => {
      for (const end of ends) end();
    });
    expect(screen.queryByRole('heading', { name: 'End of chapter 12' })).not.toBeInTheDocument();
    fireEvent.load(document.querySelector('[data-strip-index] img') as HTMLImageElement);
    await waitFor(() => expect(ends.length).toBeGreaterThan(0));
    act(() => {
      for (const end of ends) end();
    });
    expect(await screen.findByRole('heading', { name: 'End of chapter 12' })).toBeInTheDocument();
  });

  it('jumping back from the end takes the end card away and saves the page again', async () => {
    const api = mockApi(readerRoutes({ ctx: strip, settings: auto, pages: pageList(1) }));
    const view = open();
    await waitFor(() => expect(document.querySelector('[data-strip-index] img')).not.toBeNull());
    fireEvent.load(document.querySelector('[data-strip-index] img') as HTMLImageElement);
    await waitFor(() => expect(ends.length).toBeGreaterThan(0));
    act(() => {
      for (const end of ends) end();
    });
    await screen.findByRole('heading', { name: 'End of chapter 12' });
    fireEvent.keyDown(window, { key: 'Home' });
    await waitFor(() =>
      expect(screen.queryByRole('heading', { name: 'End of chapter 12' })).not.toBeInTheDocument(),
    );
    view.unmount();
    await waitFor(() =>
      expect(api.calls.filter((c) => c.method === 'PUT').at(-1)?.body).toMatchObject({ state: 'partial' }),
    );
  });
});

it('a failed open names the source, not "the source"', async () => {
  mockApi([
    ...readerRoutes({ ctx: context({ unit: { ...unit('u1', '12'), groups: ['Group A'] } }) }),
    {
      method: 'GET',
      path: '/api/reader/units/u1/pages',
      status: 503,
      body: { type: 'about:blank', title: '', status: 503, code: 'SOURCE_UNAVAILABLE', detail: '' },
    },
  ]);
  open('en');
  expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't reach MangaDex right now");
});
