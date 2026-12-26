import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { FileJob } from '../../api/types';
import { mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { ImportSection } from './ImportSection';

class FakeXhr {
  static all: FakeXhr[] = [];
  method = '';
  url = '';
  body: unknown;
  status = 0;
  responseText = '';
  aborted = false;
  upload: { onprogress: ((e: { lengthComputable: boolean; loaded: number; total: number }) => void) | null } =
    {
      onprogress: null,
    };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  constructor() {
    FakeXhr.all.push(this);
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader() {}
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.aborted = true;
    this.onabort?.();
  }
  getResponseHeader() {
    return 'application/json';
  }
  finish(status: number, body: unknown) {
    this.status = status;
    this.responseText = JSON.stringify(body);
    this.onload?.();
  }
}

const job = (over: Partial<FileJob> = {}): FileJob => ({
  id: 'j1',
  kind: 'import',
  state: 'queued',
  wait_reason: null,
  unit_id: null,
  work_id: null,
  cover_id: null,
  work_title: null,
  unit_label: null,
  source_id: 'local',
  pages_done: null,
  pages_total: null,
  received_bytes: null,
  total_bytes: null,
  attempts: 0,
  next_attempt_at: null,
  error_code: null,
  created_at: '2026-12-19T08:00:00Z',
  updated_at: '2026-12-19T08:00:00Z',
  mine: true,
  requested_by_name: null,
  error_reason: null,
  unit_number: null,
  unit_volume: null,
  unit_title: null,
  ...over,
});

let activeJobs: FileJob[] = [];
let finishedJobs: FileJob[] = [];
const routes = () => [
  {
    method: 'GET' as const,
    path: '/api/sources/local/search',
    body: {
      source_id: 'local',
      query: '',
      page: 1,
      items: [],
      next_page: null,
      resolved_from_url: false,
      hidden_by_filter: 0,
    },
  },
  {
    method: 'GET' as const,
    path: '/api/files/jobs',
    handler: ({ url }: { url: URL }) => ({
      body: { jobs: url.searchParams.get('scope') === 'active' ? activeJobs : finishedJobs, paused: false },
    }),
  },
];
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<ImportSection />, { language, session: sessionFor(owner) });
const pick = async (...files: File[]) => {
  const input = await screen.findByLabelText('Files to import (CBZ, EPUB, PDF)');
  await userEvent.upload(input, files);
};
const cbz = (name = 'Vagabond 01.cbz') => new File(['x'.repeat(100)], name, { type: 'application/zip' });

beforeEach(() => {
  FakeXhr.all = [];
  activeJobs = [];
  finishedJobs = [];
  vi.stubGlobal('XMLHttpRequest', FakeXhr);
});
afterEach(() => vi.unstubAllGlobals());

describe('ImportSection', () => {
  it('lists each chosen file with its type and a language prefilled from the name', async () => {
    mockApi(routes());
    mount();
    await pick(cbz(), new File(['x'], 'الأيام.epub'));
    const items = screen.getAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(within(items[0] as HTMLElement).getByText('Comic (CBZ)')).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).getByLabelText('Language')).toHaveValue('en');
    expect(within(items[1] as HTMLElement).getByText('Book (EPUB)')).toBeInTheDocument();
    expect(within(items[1] as HTMLElement).getByLabelText('Language')).toHaveValue('ar');
    expect(within(items[1] as HTMLElement).queryByLabelText('Reading direction')).not.toBeInTheDocument();
  });

  it('ignores files that are not CBZ, EPUB or PDF', async () => {
    mockApi(routes());
    mount();
    const input = await screen.findByLabelText('Files to import (CBZ, EPUB, PDF)');
    await userEvent.upload(input, new File(['x'], 'notes.txt'), { applyAccept: false });
    expect(screen.queryAllByRole('listitem')).toHaveLength(0);
  });

  it('upload shows progress and the resulting job', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    const xhr = FakeXhr.all[0] as FakeXhr;
    const url = new URL(xhr.url, 'http://localhost');
    expect(xhr.method).toBe('PUT');
    expect(url.pathname).toBe('/api/files/imports');
    expect(url.searchParams.get('name')).toBe('Vagabond 01.cbz');
    expect(url.searchParams.get('type')).toBe('cbz');
    expect(url.searchParams.get('direction')).toBe('ltr');
    expect(url.searchParams.get('language')).toBe('en');
    expect(url.searchParams.has('work_id')).toBe(false);
    xhr.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 });
    const bar = await screen.findByRole('progressbar', { name: 'Vagabond 01' });
    expect(bar).toHaveAttribute('aria-valuenow', '50');
    expect(screen.getByText('Uploading: 50%')).toBeInTheDocument();
    activeJobs = [job({ state: 'running' })];
    xhr.finish(202, job());
    expect(await screen.findByText('Checking the file…')).toBeInTheDocument();
    activeJobs = [];
    finishedJobs = [job({ state: 'done' })];
    expect(await screen.findByText('Added to “My files”.', {}, { timeout: 4000 })).toBeInTheDocument();
  });

  it('uploads one file at a time', async () => {
    mockApi(routes());
    mount();
    await pick(cbz('a.cbz'), cbz('b.cbz'));
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    expect(FakeXhr.all).toHaveLength(1);
    (FakeXhr.all[0] as FakeXhr).finish(202, job({ id: 'j1' }));
    await vi.waitFor(() => expect(FakeXhr.all).toHaveLength(2));
    expect(new URL((FakeXhr.all[1] as FakeXhr).url, 'http://localhost').searchParams.get('name')).toBe(
      'b.cbz',
    );
  });

  it('an IMPORT_INVALID reason is shown as a sentence, never the code', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    (FakeXhr.all[0] as FakeXhr).finish(422, problem('IMPORT_INVALID', 422, { reason: 'encrypted' }));
    expect(await screen.findByText('The file is password-protected.')).toBeInTheDocument();
    expect(screen.queryByText(/encrypted|IMPORT_INVALID/)).not.toBeInTheDocument();
  });

  it('an IMPORT_INVALID without a reason shows the generic sentence', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    (FakeXhr.all[0] as FakeXhr).finish(422, problem('IMPORT_INVALID', 422));
    expect(
      await screen.findByText(
        "This file can't be added. It may be damaged or not a supported book or comic.",
      ),
    ).toBeInTheDocument();
  });

  it('a job that fails after the upload shows its reason too', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    finishedJobs = [job({ state: 'failed', error_code: 'IMPORT_INVALID:no_images' })];
    (FakeXhr.all[0] as FakeXhr).finish(202, job());
    expect(await screen.findByText('The archive has no pages.', {}, { timeout: 4000 })).toBeInTheDocument();
  });

  it('a job failed with error_reason no_images shows its sentence', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    finishedJobs = [job({ state: 'failed', error_code: 'IMPORT_INVALID', error_reason: 'no_images' })];
    (FakeXhr.all[0] as FakeXhr).finish(202, job());
    expect(await screen.findByText('The archive has no pages.', {}, { timeout: 4000 })).toBeInTheDocument();
  });

  it('a job failed with an unknown reason token shows the generic sentence', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    finishedJobs = [job({ state: 'failed', error_code: 'IMPORT_INVALID', error_reason: 'brand_new_token' })];
    (FakeXhr.all[0] as FakeXhr).finish(202, job());
    expect(
      await screen.findByText(
        'The file is damaged, or is not a supported comic or book.',
        {},
        { timeout: 4000 },
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/brand_new_token/)).not.toBeInTheDocument();
  });

  it.each([
    ['type_mismatch', 'The file’s contents do not match its type.'],
    ['incomplete_upload', 'The upload did not arrive in full. Try again.'],
    ['drm', 'The file is protected by DRM and can’t be opened.'],
    ['invalid_epub', 'This EPUB is damaged or not valid.'],
    ['invalid_pdf', 'This PDF is damaged or not valid.'],
    ['missing_pages', 'Some pages of the file are missing.'],
    ['unreadable', 'The file couldn’t be read.'],
    ['not_a_local_work', 'The work you chose is not in “My files”.'],
    ['crashed', 'The check stopped unexpectedly. Try again.'],
  ])('E54 %s shows its sentence', async (reason, sentence) => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    (FakeXhr.all[0] as FakeXhr).finish(422, problem('IMPORT_INVALID', 422, { reason }));
    expect(await screen.findByText(sentence)).toBeInTheDocument();
  });

  it('an Arabic file name is shown as its stem with dir=auto, and the progress line omits it', async () => {
    mockApi(routes());
    mount('ar');
    await userEvent.upload(await screen.findByLabelText(/CBZ/), new File(['x'], 'هجوم العمالقة 3.cbz'));
    const name = screen.getByText('هجوم العمالقة 3');
    expect(name.closest('bdi')).toHaveAttribute('dir', 'auto');
    await userEvent.click(screen.getByRole('button', { name: 'رفع' }));
    const xhr = FakeXhr.all[0] as FakeXhr;
    xhr.upload.onprogress?.({ lengthComputable: true, loaded: 30, total: 100 });
    const status = await screen.findByRole('status');
    expect(status.textContent).not.toContain('هجوم');
    expect(status.textContent).toContain('30');
  });

  it('a cancelled entry can be uploaded again, quietly', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    await userEvent.click(screen.getByRole('button', { name: 'Cancel upload' }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: 'Upload again' }));
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    await vi.waitFor(() => expect(FakeXhr.all).toHaveLength(2));
  });

  it('hides the direction choice for an EPUB (the book decides) but not for a CBZ', async () => {
    mockApi(routes());
    mount();
    await pick(new File(['x'], 'book.epub'), cbz());
    const items = screen.getAllByRole('listitem');
    expect(within(items[0] as HTMLElement).queryByLabelText('Reading direction')).not.toBeInTheDocument();
    expect(within(items[1] as HTMLElement).getByLabelText('Reading direction')).toBeInTheDocument();
  });

  it('hides the add-to-a-work choice when the works list fails', async () => {
    mockApi([
      {
        method: 'GET',
        path: '/api/sources/local/search',
        status: 422,
        body: problem('VALIDATION_FAILED', 422),
      },
      { method: 'GET', path: '/api/files/jobs', body: { jobs: [], paused: false } },
    ]);
    mount();
    await pick(cbz());
    await vi.waitFor(() => expect(screen.getByLabelText('Language')).toBeInTheDocument());
    expect(screen.queryByLabelText('Add to a work')).not.toBeInTheDocument();
  });

  it('IMPORT_TOO_LARGE is a sentence', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    (FakeXhr.all[0] as FakeXhr).finish(413, problem('IMPORT_TOO_LARGE', 413));
    expect(await screen.findByText('This file is larger than the allowed size.')).toBeInTheDocument();
  });

  it('cancel aborts the XHR', async () => {
    mockApi(routes());
    mount();
    await pick(cbz());
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    await userEvent.click(screen.getByRole('button', { name: 'Cancel upload' }));
    expect((FakeXhr.all[0] as FakeXhr).aborted).toBe(true);
    expect(await screen.findByText('Upload cancelled.')).toBeInTheDocument();
  });

  it('adds to an existing work: resolves it first and sends work_id', async () => {
    const api = mockApi([
      {
        method: 'GET',
        path: '/api/sources/local/search',
        body: {
          source_id: 'local',
          query: '',
          page: 1,
          next_page: null,
          resolved_from_url: false,
          hidden_by_filter: 0,
          items: [
            {
              source_id: 'local',
              source_key: 'local:1',
              title: 'Vagabond',
              alt_titles: [],
              description: null,
              creator: null,
              content_type: 'manga',
              original_language: null,
              languages: ['en'],
              content_rating: null,
              cover_id: null,
              source_url: null,
            },
          ],
        },
      },
      { method: 'GET', path: '/api/files/jobs', body: { jobs: [], paused: false } },
      {
        method: 'POST',
        path: '/api/works/resolve',
        status: 200,
        body: { work_id: 'w-vg', track_id: 't-vg', created: false },
      },
    ]);
    mount();
    await pick(cbz());
    const select = await screen.findByLabelText('Add to a work');
    await vi.waitFor(() =>
      expect(within(select).getByRole('option', { name: 'Vagabond' })).toBeInTheDocument(),
    );
    await userEvent.selectOptions(select, 'local:1');
    await userEvent.click(screen.getByRole('button', { name: 'Upload' }));
    await vi.waitFor(() => expect(FakeXhr.all).toHaveLength(1));
    expect(api.calls.find((c) => c.path === '/api/works/resolve')?.body).toEqual({
      source_id: 'local',
      source_key: 'local:1',
    });
    expect(new URL((FakeXhr.all[0] as FakeXhr).url, 'http://localhost').searchParams.get('work_id')).toBe(
      'w-vg',
    );
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(routes());
    const { container } = mount(language);
    const input = await screen.findByLabelText(/CBZ/);
    await userEvent.upload(input, cbz());
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('ImportSection: copy (F4)', () => {
  it('labels the file row "Add files" in English', async () => {
    mockApi(routes());
    mount();
    expect(await screen.findByText('Add files')).toBeInTheDocument();
  });

  it('labels the file row «أضف ملفات» in Arabic', async () => {
    mockApi(routes());
    mount('ar');
    expect(await screen.findByText('أضف ملفات')).toBeInTheDocument();
  });
});
