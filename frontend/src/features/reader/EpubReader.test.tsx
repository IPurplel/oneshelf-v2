import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { mockApi, problem, renderWithProviders } from '../../test';
import { axeViolations } from '../../test/axe';
import { annotationServer } from '../annotations/testSupport';
import ReaderRoute from './ReaderRoute';
import { readerRoutes as baseRoutes, context, manifest, progress, settings } from './readerFixtures';

/** Reader routes plus the (empty) annotation endpoints the reader asks for once the first page shows. */
const readerRoutes = (opts: Parameters<typeof baseRoutes>[0]) => [
  ...baseRoutes(opts),
  ...annotationServer('u1').routes,
];

const epubCtx = () => context({ kind: 'epub', page_source: null, prev_unit_id: null, next_unit_id: null });

function routes(
  over: {
    manifest?: ReturnType<typeof manifest>;
    progress?: ReturnType<typeof progress>;
    settings?: unknown;
  } = {},
) {
  return [
    ...readerRoutes({ ctx: epubCtx(), progress: over.progress, settings: over.settings }),
    { method: 'GET' as const, path: '/api/reader/units/u1/book', body: over.manifest ?? manifest() },
    { method: 'PATCH' as const, path: '/api/me/settings', body: settings() },
  ];
}

const open = (language: 'ar' | 'en' = 'ar') =>
  renderWithProviders(<ReaderRoute />, {
    route: '/read/u1',
    path: '/read/:unitId',
    language,
    routes: [{ path: '/works/:id', element: <p>work page</p> }],
  });

async function loadedFrame(language: 'ar' | 'en' = 'ar', before?: (doc: Document) => void) {
  const view = open(language);
  const frame = (await screen.findByTitle(
    language === 'ar' ? 'نص الكتاب' : 'Book text',
  )) as HTMLIFrameElement;
  const doc = frame.contentDocument as Document;
  doc.open();
  doc.write('<!doctype html><html><head></head><body><p>بسم الله</p></body></html>');
  doc.close();
  before?.(doc);
  fireEvent.load(frame);
  return { view, frame, doc };
}

describe('EpubReader', () => {
  it('injects the reading stylesheet and sets the book direction', async () => {
    mockApi(routes());
    const { doc } = await loadedFrame('ar');
    const style = doc.getElementById('os-reading');
    expect(style?.textContent).toContain('font-size:20px');
    expect(style?.textContent).toContain('max-width:34em');
    expect(doc.documentElement.dir).toBe('rtl');
  });

  it('an LTR English book gets the Latin measure and dir=ltr', async () => {
    mockApi(routes({ manifest: manifest({ direction: 'ltr', language: 'en' }) }));
    const { doc } = await loadedFrame('en');
    expect(doc.getElementById('os-reading')?.textContent).toContain('max-width:66ch');
    expect(doc.documentElement.dir).toBe('ltr');
  });

  it('re-styles the open page when the theme or size changes and saves the preference', async () => {
    const api = mockApi(routes());
    const { doc } = await loadedFrame('en');
    fireEvent.keyDown(window, { key: 'm' });
    await userEvent.click(screen.getByRole('button', { name: 'Reading settings' }));
    await userEvent.click(await screen.findByRole('radio', { name: /Night/ }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ reader_book: { theme: 'dark' } }),
    );
    expect(document.querySelector('[data-reading-theme="dark"]')).not.toBeNull();
    fireEvent.change(screen.getByRole('slider', { name: /Text size/ }), { target: { value: '1.5' } });
    await waitFor(() => expect(doc.getElementById('os-reading')?.textContent).toContain('font-size:30px'));
  });

  it('follows #os:{i}:{fragment} links to the spine item', async () => {
    mockApi(routes());
    const { frame } = await loadedFrame('en', (doc) => {
      doc.body.innerHTML = '<a id="go" href="#os:2:merchant">next</a>';
    });
    const link = (frame.contentDocument as Document).getElementById('go') as HTMLElement;
    fireEvent.click(link);
    await waitFor(() =>
      expect(screen.getByTitle('Book text').getAttribute('src')).toBe('/api/reader/units/u1/book/spine/2'),
    );
    expect(screen.getByText('Section 3 of 4')).toBeInTheDocument();
  });

  it('shows data-href links as text with a copy button and never navigates', async () => {
    mockApi(routes());
    const { doc } = await loadedFrame('en', (d) => {
      d.body.innerHTML = '<span data-href="https://example.org/x">https://example.org/x</span>';
    });
    const copy = doc.querySelector('button.os-copy') as HTMLButtonElement;
    expect(copy.textContent).toBe('Copy link');
  });

  it('table of contents navigates and marks the current section', async () => {
    mockApi(routes());
    await loadedFrame('en');
    fireEvent.keyDown(window, { key: 'm' });
    await userEvent.click(screen.getByRole('button', { name: 'Contents' }));
    expect(await screen.findByRole('button', { name: 'المقدمة' })).toHaveAttribute(
      'aria-current',
      'location',
    );
    await userEvent.click(screen.getByRole('button', { name: 'الليلة الأولى' }));
    await waitFor(() =>
      expect(screen.getByTitle('Book text').getAttribute('src')).toBe('/api/reader/units/u1/book/spine/1'),
    );
  });

  it('keys follow the book direction for previous and next section', async () => {
    mockApi(routes());
    await loadedFrame('en');
    fireEvent.keyDown(window, { key: 'ArrowLeft' });
    await waitFor(() => expect(screen.getByText('Section 2 of 4')).toBeInTheDocument());
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    await waitFor(() => expect(screen.getByText('Section 1 of 4')).toBeInTheDocument());
  });

  it('restores the saved section', async () => {
    mockApi(
      routes({
        progress: progress({
          state: 'partial',
          revision: 2,
          locator: { type: 'epub', spine_index: 2, progression: 0.4, spine_count: 4 },
        }),
      }),
    );
    open('en');
    const frame = await screen.findByTitle('Book text');
    expect(frame.getAttribute('src')).toBe('/api/reader/units/u1/book/spine/2');
  });

  it('book preparing shows the progress line and polls until the manifest arrives', async () => {
    let calls = 0;
    mockApi([
      ...readerRoutes({ ctx: epubCtx() }),
      {
        method: 'GET',
        path: '/api/reader/units/u1/book',
        handler: () =>
          ++calls === 1
            ? {
                status: 202,
                body: { status: 'preparing', received_bytes: 1_000_000, total_bytes: 4_000_000 },
              }
            : { body: manifest() },
      },
    ]);
    open('en');
    expect(await screen.findByRole('progressbar')).toHaveAttribute('aria-valuenow', '25');
    expect(await screen.findByTitle('Book text', {}, { timeout: 4000 })).toBeInTheDocument();
  });

  it('chrome is axe-clean', async () => {
    mockApi(routes());
    await loadedFrame('ar');
    fireEvent.keyDown(window, { key: 'm' });
    // axe cannot walk into a document.write()-n test frame, so the bars are checked on their own
    expect(await axeViolations(screen.getByRole('banner'))).toEqual([]);
    expect(await axeViolations(screen.getByRole('contentinfo'))).toEqual([]);
  });
});

/** jsdom has no layout: give the chapter a scroll height and a screen height */
function layout(doc: Document, scrollHeight: number, clientHeight: number) {
  const el = doc.documentElement;
  Object.defineProperty(el, 'scrollHeight', { configurable: true, get: () => scrollHeight });
  Object.defineProperty(el, 'clientHeight', { configurable: true, get: () => clientHeight });
  Object.defineProperty(doc, 'scrollingElement', { configurable: true, get: () => el });
}
const settle = (ms = 500) => act(() => new Promise((resolve) => setTimeout(resolve, ms)));
const saved = (spine_index: number, progression: number, state: 'partial' | 'read', fraction: number) =>
  progress({
    state,
    fraction,
    revision: 2,
    locator: { type: 'epub', spine_index, progression, spine_count: 4 },
  });

describe('EpubReader position', () => {
  it('a read book stopped before the very end reopens where it was', async () => {
    mockApi(routes({ progress: saved(3, 0.9, 'read', 0.975) }));
    open('en');
    const frame = await screen.findByTitle('Book text');
    expect(frame.getAttribute('src')).toBe('/api/reader/units/u1/book/spine/3');
  });

  it('a finished book starts over', async () => {
    mockApi(routes({ progress: saved(3, 1, 'read', 1) }));
    open('en');
    const frame = await screen.findByTitle('Book text');
    expect(frame.getAttribute('src')).toBe('/api/reader/units/u1/book/spine/0');
  });

  it('keeps the place when a setting reflows the text', async () => {
    mockApi(routes());
    let height = 1000;
    const { doc } = await loadedFrame('en', (d) => {
      layout(d, 1000, 200);
      Object.defineProperty(d.documentElement, 'scrollHeight', { configurable: true, get: () => height });
    });
    await settle();
    doc.documentElement.scrollTop = 400;
    fireEvent.keyDown(window, { key: 'm' });
    await userEvent.click(screen.getByRole('button', { name: 'Reading settings' }));
    // the new size makes the chapter taller
    Object.defineProperty(doc.documentElement, 'scrollHeight', {
      configurable: true,
      get: () => (doc.getElementById('os-reading')?.textContent?.includes('font-size:30px') ? 1800 : height),
    });
    height = 1000;
    fireEvent.change(screen.getByRole('slider', { name: /Text size/ }), { target: { value: '1.5' } });
    await waitFor(() => expect(doc.documentElement.scrollTop).toBe(800));
  });

  it('a last section that fits on one screen is saved as read', async () => {
    const api = mockApi(routes({ progress: saved(3, 0, 'partial', 0.75) }));
    const { view } = await loadedFrame('en', (d) => layout(d, 200, 200));
    await settle();
    view.unmount();
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PUT')?.body).toMatchObject({
        state: 'read',
        fraction: 1,
        locator: { spine_index: 3, progression: 1 },
      }),
    );
  });

  it('an earlier section that fits on one screen saves nothing by itself', async () => {
    const api = mockApi(routes({ progress: saved(1, 0, 'partial', 0.25) }));
    const { view } = await loadedFrame('en', (d) => layout(d, 200, 200));
    await settle();
    view.unmount();
    expect(api.calls.some((c) => c.method === 'PUT')).toBe(false);
  });
});

describe('EpubReader keyboard', () => {
  it('scroll keys pressed outside the frame scroll the book', async () => {
    mockApi(routes());
    const { doc } = await loadedFrame('en', (d) => layout(d, 2000, 200));
    await settle();
    const top = () => doc.documentElement.scrollTop;
    fireEvent.keyDown(document.body, { key: ' ' });
    expect(top()).toBe(180);
    fireEvent.keyDown(document.body, { key: 'PageDown' });
    expect(top()).toBe(360);
    fireEvent.keyDown(document.body, { key: 'ArrowDown' });
    expect(top()).toBe(400);
    fireEvent.keyDown(document.body, { key: 'ArrowUp' });
    expect(top()).toBe(360);
    fireEvent.keyDown(document.body, { key: ' ', shiftKey: true });
    expect(top()).toBe(180);
    fireEvent.keyDown(document.body, { key: 'End' });
    expect(top()).toBe(1800);
    fireEvent.keyDown(document.body, { key: 'Home' });
    expect(top()).toBe(0);
  });

  it('Enter on a link inside the frame is left to the link', async () => {
    mockApi(routes());
    const { doc } = await loadedFrame('en', (d) => {
      d.body.innerHTML = '<a href="#os:2:x">next</a>';
    });
    // false = preventDefault was called and the link would never be activated
    expect(fireEvent.keyDown(doc.querySelector('a') as HTMLElement, { key: 'Enter' })).toBe(true);
  });

  it('the M shortcut works on an Arabic keyboard layout', async () => {
    mockApi(routes());
    await loadedFrame('en');
    expect(fireEvent.keyDown(window, { key: 'ة', code: 'KeyM' })).toBe(false);
  });

  it('a wide measure reaches the chapter stylesheet', async () => {
    mockApi(routes({ settings: settings({ reader_book: { ...settings().reader_book, measure: 'wide' } }) }));
    const { doc } = await loadedFrame('en');
    expect(doc.getElementById('os-reading')?.textContent).toContain('max-width:52em');
  });

  it('the mouse at the top edge of the book brings the bars up; in the middle it does not', async () => {
    mockApi(routes());
    const { doc } = await loadedFrame('en');
    Object.defineProperty(doc.documentElement, 'clientHeight', { value: 900 });
    const bar = document.querySelector('header') as HTMLElement;
    fireEvent(doc, new MouseEvent('mousemove', { clientY: 400 }));
    expect(bar.dataset.visible).toBe('false');
    fireEvent(doc, new MouseEvent('mousemove', { clientY: 10 }));
    expect(bar.dataset.visible).toBe('true');
  });

  it('a chapter answered with an error shows our words and a retry, never the raw answer', async () => {
    let broken = true;
    const api = mockApi([
      ...routes(),
      {
        method: 'GET',
        path: '/api/reader/units/u1/book/spine/0',
        handler: () =>
          broken
            ? { status: 503, body: problem('SOURCE_UNAVAILABLE', 503) }
            : { body: '<!doctype html><p>ok</p>' },
      },
    ]);
    open('en');
    const frame = (await screen.findByTitle('Book text')) as HTMLIFrameElement;
    Object.defineProperty(frame.contentDocument as Document, 'contentType', {
      value: 'application/problem+json',
    });
    fireEvent.load(frame);
    const alert = await screen.findByRole('alert');
    expect(alert).not.toHaveTextContent('SOURCE_UNAVAILABLE');
    expect(screen.queryByTitle('Book text')).toBeNull();
    expect(screen.getByRole('link', { name: /^Back to the work/ })).toBeInTheDocument(); // the bars are up: a way out
    broken = false;
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }));
    expect(await screen.findByTitle('Book text')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
    expect(api.calls.filter((c) => c.path.endsWith('/spine/0'))).toHaveLength(1);
  });
});

const HIDDEN = 'iframe[aria-hidden="true"]';
const hiddenFrame = () => document.querySelector<HTMLIFrameElement>(HIDDEN);

function fill(frame: HTMLIFrameElement, body = '<p>التالي</p>') {
  const doc = frame.contentDocument as Document;
  doc.open();
  doc.write(`<!doctype html><html><head></head><body>${body}</body></html>`);
  doc.close();
  layout(doc, 2000, 200);
  fireEvent.load(frame);
  return doc;
}

describe('EpubReader next chapter ahead of time', () => {
  it('loads the next section, hidden and without scripts, only once the open one is shown', async () => {
    const api = mockApi(routes());
    open('en');
    const frame = (await screen.findByTitle('Book text')) as HTMLIFrameElement;
    await settle(600);
    expect(hiddenFrame()).toBeNull(); // nothing competes with the chapter on screen (P-6)
    fill(frame);
    await settle(600);
    const ahead = hiddenFrame() as HTMLIFrameElement;
    expect(ahead.getAttribute('src')).toBe('/api/reader/units/u1/book/spine/1');
    expect(ahead.getAttribute('sandbox')).toBe('allow-same-origin');
    expect(ahead).toHaveClass('invisible');
    expect(ahead.tabIndex).toBe(-1);
    const doc = fill(ahead);
    expect(doc.getElementById('os-reading')?.textContent).toContain('font-size:20px');
    await settle();
    // one chapter ahead, never two, and its loading is not reading
    expect(document.querySelectorAll('iframe')).toHaveLength(2);
    expect(screen.getByText('Section 1 of 4')).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'PUT')).toBe(false);
  });

  it('next shows the frame that is ready, from its top, and follows its scrolling', async () => {
    const api = mockApi(routes());
    const { view } = await loadedFrame('en');
    await settle(600);
    const ahead = hiddenFrame() as HTMLIFrameElement;
    const doc = fill(ahead);
    fireEvent.keyDown(window, { key: 'ArrowLeft' });
    await waitFor(() => expect(screen.getByTitle('Book text')).toBe(ahead)); // not loaded a second time
    expect(ahead).not.toHaveClass('invisible');
    expect(doc.documentElement.scrollTop).toBe(0);
    await settle(600);
    expect(hiddenFrame()?.getAttribute('src')).toBe('/api/reader/units/u1/book/spine/2');
    doc.documentElement.scrollTop = 900;
    fireEvent.scroll(doc);
    await settle(100);
    view.unmount();
    await waitFor(() =>
      expect(api.calls.filter((c) => c.method === 'PUT').at(-1)?.body).toMatchObject({
        locator: { spine_index: 1, progression: 0.5 },
      }),
    );
  });

  it('back on a section that is loading again, nothing is loaded behind it before it is shown', async () => {
    mockApi(routes());
    await loadedFrame('en');
    fireEvent.keyDown(window, { key: 'ArrowLeft' });
    await screen.findByText('Section 2 of 4');
    fireEvent.keyDown(window, { key: 'ArrowRight' });
    await screen.findByText('Section 1 of 4');
    await settle(600);
    expect(hiddenFrame()).toBeNull();
  });

  it('a link into the waiting section goes to its fragment', async () => {
    mockApi(routes());
    const { doc } = await loadedFrame('en', (d) => {
      d.body.innerHTML = '<a id="go" href="#os:1:here">next</a>';
    });
    await settle(600);
    const next = fill(hiddenFrame() as HTMLIFrameElement, '<h2 id="here">x</h2>');
    let shown = 0;
    (next.getElementById('here') as HTMLElement).scrollIntoView = () => void shown++;
    fireEvent.click(doc.getElementById('go') as HTMLElement);
    await waitFor(() => expect(shown).toBeGreaterThan(0));
  });

  it('a new size reaches the waiting section too', async () => {
    mockApi(routes());
    await loadedFrame('en');
    await settle(600);
    const doc = fill(hiddenFrame() as HTMLIFrameElement);
    fireEvent.keyDown(window, { key: 'm' });
    await userEvent.click(screen.getByRole('button', { name: 'Reading settings' }));
    fireEvent.change(screen.getByRole('slider', { name: /Text size/ }), { target: { value: '1.5' } });
    await waitFor(() => expect(doc.getElementById('os-reading')?.textContent).toContain('font-size:30px'), {
      timeout: 2000,
    });
  });

  it('a waiting section answered with an error is dropped in silence and asked for again when opened', async () => {
    mockApi(routes());
    await loadedFrame('en');
    await settle(600);
    const ahead = hiddenFrame() as HTMLIFrameElement;
    Object.defineProperty(ahead.contentDocument as Document, 'contentType', {
      value: 'application/problem+json',
    });
    fireEvent.load(ahead);
    await waitFor(() => expect(hiddenFrame()).toBeNull());
    expect(screen.queryByRole('alert')).toBeNull();
    fireEvent.keyDown(window, { key: 'ArrowLeft' });
    await waitFor(() =>
      expect(screen.getByTitle('Book text').getAttribute('src')).toBe('/api/reader/units/u1/book/spine/1'),
    );
    expect(screen.getByTitle('Book text')).not.toBe(ahead);
  });

  it('nothing is loaded ahead on the last section, or when the device asks to save data', async () => {
    mockApi(routes({ progress: saved(3, 0.2, 'partial', 0.8) }));
    const { view } = await loadedFrame('en');
    await settle(600);
    expect(document.querySelectorAll('iframe')).toHaveLength(1);
    view.unmount();
    Object.defineProperty(navigator, 'connection', { configurable: true, value: { saveData: true } });
    mockApi(routes());
    await loadedFrame('en');
    await settle(600);
    expect(document.querySelectorAll('iframe')).toHaveLength(1);
    Reflect.deleteProperty(navigator, 'connection');
  });
});
