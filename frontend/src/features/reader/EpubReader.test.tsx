import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { mockApi, renderWithProviders } from '../../test';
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
