import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { BackupSection } from './BackupSection';
import { backupList, filesSettings, storageStatus } from './files.fixtures';
import { StorageSection } from './StorageSection';

const routes = (list = backupList()) => [
  { method: 'GET' as const, path: '/api/backups', body: list },
  { method: 'GET' as const, path: '/api/settings/files', body: filesSettings() },
  {
    method: 'PUT' as const,
    path: '/api/settings/files',
    handler: ({ body }: { body: unknown }) => ({ body }),
  },
];
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<BackupSection />, { language, session: sessionFor(owner) });

describe('BackupSection', () => {
  it('lists backups with date, size and whether they were checked', async () => {
    mockApi(routes());
    mount();
    const items = await screen.findAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(within(items[0] as HTMLElement).getByText('Checked')).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).getByText(/48 MB/)).toBeInTheDocument();
    expect(within(items[1] as HTMLElement).getByText('Not checked')).toBeInTheDocument();
  });

  it('keeps the five newest in sight and the older ones behind one line that says how many', async () => {
    const item = backupList().items[0] as ReturnType<typeof backupList>['items'][number];
    const items = Array.from({ length: 8 }, (_, i) => ({ ...item, name: `b${i}` }));
    mockApi(routes(backupList({ items })));
    mount();
    const older = (await screen.findByText('Older backups (3)')).closest('details') as HTMLDetailsElement;
    expect(older.open).toBe(false);
    expect(within(older).getAllByRole('listitem', { hidden: true })).toHaveLength(3);
    expect(screen.getAllByRole('listitem', { hidden: true })).toHaveLength(8);
  });

  it('says so when there are no backups', async () => {
    mockApi(routes(backupList({ items: [] })));
    mount();
    expect(await screen.findByText('No backups yet.')).toBeInTheDocument();
  });

  it('saving the time PUTs E55 with the whole object', async () => {
    const api = mockApi(routes());
    mount();
    const time = await screen.findByLabelText('Backup time (server time)');
    await userEvent.clear(time);
    await userEvent.type(time, '03:15');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual(filesSettings({ backup_time: '03:15' }));
  });

  it('the backup switch PUTs at once', async () => {
    const api = mockApi(routes());
    mount();
    await userEvent.click(await screen.findByRole('switch', { name: 'Back up every night' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual(filesSettings({ backup_enabled: false }));
  });

  it('refuses retention values outside the allowed range without a request', async () => {
    const api = mockApi(routes());
    mount();
    const daily = await screen.findByLabelText('Daily backups to keep');
    await userEvent.clear(daily);
    await userEvent.type(daily, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(screen.getByText('Daily: 1 to 60. Weekly: 0 to 52.')).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'PUT')).toBe(false);
  });

  it.each([
    ['٤:٣٠', '04:30'],
    ['4:30', '04:30'],
    ['430', '04:30'],
    ['٠٣١٥', '03:15'],
  ])('%s is saved as %s', async (typed, saved) => {
    const api = mockApi(routes());
    mount();
    const time = await screen.findByLabelText('Backup time (server time)');
    await userEvent.clear(time);
    await userEvent.type(time, typed);
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toMatchObject({ backup_time: saved });
  });

  it('the time field is a text field with a full keyboard, and its error is tied to it', async () => {
    mockApi(routes());
    mount();
    const time = await screen.findByLabelText('Backup time (server time)');
    expect(time).toHaveAttribute('inputmode', 'text');
    await userEvent.clear(time);
    await userEvent.type(time, '25:99');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    const error = screen.getByText('Enter a time such as 04:30.');
    expect(time.getAttribute('aria-describedby')).toContain(error.id);
  });

  it('shows the time of day on the next backup and on each backup', async () => {
    mockApi(routes());
    mount();
    const next = await screen.findByText(/Next backup:/);
    expect(next.textContent).toMatch(/\d{1,2}:\d{2}/);
    const items = screen.getAllByRole('listitem');
    expect(items[0]?.textContent).toMatch(/\d{1,2}:\d{2}/);
  });

  it('does not claim the disk is missing when the backup root is unadopted', async () => {
    mockApi(routes(backupList({ location_state: 'unadopted', items: [] })));
    mount();
    await screen.findByText('No backups yet.');
    expect(screen.queryByText('Disk not connected; nothing was deleted.')).not.toBeInTheDocument();
  });

  it('after Back up now the storage list is read again', async () => {
    let storageReads = 0;
    mockApi([
      { method: 'GET', path: '/api/backups', body: backupList() },
      { method: 'GET', path: '/api/settings/files', body: filesSettings() },
      {
        method: 'GET',
        path: '/api/storage',
        handler: () => {
          storageReads += 1;
          return { body: storageStatus() };
        },
      },
      { method: 'POST', path: '/api/backups', status: 202, body: backupList() },
    ]);
    renderWithProviders(
      <>
        <StorageSection />
        <BackupSection />
      </>,
      { language: 'en', session: sessionFor(owner) },
    );
    await screen.findByText('Saved files: 42 (12 GB)');
    const before = storageReads;
    await userEvent.click(await screen.findByRole('button', { name: 'Back up now' }));
    await vi.waitFor(() => expect(storageReads).toBeGreaterThan(before));
  });

  it('Back up now posts E56 and shows running', async () => {
    let running = false;
    const api = mockApi([
      { method: 'GET', path: '/api/backups', handler: () => ({ body: backupList({ running }) }) },
      { method: 'GET', path: '/api/settings/files', body: filesSettings() },
      {
        method: 'POST',
        path: '/api/backups',
        handler: () => {
          running = true;
          return { status: 202, body: backupList({ running: true }) };
        },
      },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Back up now' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'POST')).toBe(true));
    expect(await screen.findByRole('status')).toHaveTextContent('Backing up…');
    expect(screen.getByRole('button', { name: /Back up now/ })).toHaveAttribute('aria-disabled', 'true');
  });

  it('a 409 (one is already running) is treated as running, not as an error', async () => {
    mockApi([
      { method: 'GET', path: '/api/backups', body: backupList() },
      { method: 'GET', path: '/api/settings/files', body: filesSettings() },
      { method: 'POST', path: '/api/backups', status: 409, body: problem('BACKUP_RUNNING', 409) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Back up now' }));
    await vi.waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  });

  it('a 409 with another code is still an error', async () => {
    mockApi([
      { method: 'GET', path: '/api/backups', body: backupList() },
      { method: 'GET', path: '/api/settings/files', body: filesSettings() },
      { method: 'POST', path: '/api/backups', status: 409, body: problem('VALIDATION_FAILED', 409) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Back up now' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('a failed last run and a missing backup disk are explained', async () => {
    mockApi(routes(backupList({ last_error_code: 'STORAGE_UNAVAILABLE', location_state: 'unavailable' })));
    mount();
    expect(await screen.findByText(/The last backup did not finish/)).toBeInTheDocument();
    expect(screen.getByText('Disk not connected; nothing was deleted.')).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(routes());
    const { container } = mount(language);
    await screen.findAllByRole('listitem');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('BackupSection: ui-refresh review fixes', () => {
  it('has no row label repeating the Save or Back up now buttons (F3)', async () => {
    mockApi(routes());
    mount();
    await screen.findByLabelText('Backup time (server time)');
    expect(screen.getAllByText('Save')).toHaveLength(1);
    expect(screen.getAllByText('Back up now')).toHaveLength(1);
  });

  it('Save confirms inline on the button, with no toast (F1)', async () => {
    mockApi(routes());
    mount();
    const time = await screen.findByLabelText('Backup time (server time)');
    await userEvent.clear(time);
    await userEvent.type(time, '03:15');
    const button = screen.getByRole('button', { name: 'Save' });
    await userEvent.click(button);
    await vi.waitFor(() => expect(button.querySelector('[aria-live="polite"]')).toHaveTextContent('Saved'));
    expect(screen.queryByRole('status', { name: /Saved/ })).not.toBeInTheDocument();
  });

  it('the nightly switch is the shared SwitchControl (D5)', async () => {
    mockApi(routes());
    mount();
    const sw = await screen.findByRole('switch', { name: 'Back up every night' });
    expect(sw).toHaveClass('os-press');
    expect(sw).toHaveClass('min-h-11');
  });

  it('backup items carry no middle dot', async () => {
    mockApi(routes());
    mount();
    const items = await screen.findAllByRole('listitem');
    expect(items[0]?.textContent).not.toContain('·');
  });
});
