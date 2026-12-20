import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { filesSettings, storageStatus } from './files.fixtures';
import { StorageSection } from './StorageSection';

const unavailable = storageStatus({
  roots: [
    { kind: 'data', state: 'ok', free_bytes: 100, total_bytes: 200 },
    { kind: 'cache', state: 'ok', free_bytes: 100, total_bytes: 200 },
    { kind: 'content', state: 'unavailable', free_bytes: null, total_bytes: null },
    { kind: 'backup', state: 'unadopted', free_bytes: 5 * 1024 ** 3, total_bytes: 10 * 1024 ** 3 },
  ],
});
const routes = (status = storageStatus()) => [
  { method: 'GET' as const, path: '/api/storage', body: status },
  { method: 'GET' as const, path: '/api/settings/files', body: filesSettings() },
];
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<StorageSection />, { language, session: sessionFor(owner) });

describe('StorageSection', () => {
  it('lists the four roots by name with state in words and free/total space', async () => {
    mockApi(routes());
    mount();
    const rows = await screen.findAllByRole('listitem');
    expect(rows).toHaveLength(4);
    expect(within(rows[2] as HTMLElement).getByText('Saved files')).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText('Working')).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText(/640 GB free of 931 GB/)).toBeInTheDocument();
    expect(screen.getByText('Saved files: 42 (12 GB)')).toBeInTheDocument();
  });

  it('groups the disks, shows a usage line only for a working disk, and groups the safety rows', async () => {
    mockApi(routes(unavailable));
    mount();
    expect(await screen.findByRole('heading', { name: 'Disks' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Download limits' })).toBeInTheDocument();
    const rows = screen.getAllByRole('listitem');
    expect(rows[0]?.querySelector('.os-fill')).not.toBeNull();
    expect(rows[2]?.querySelector('.os-fill')).toBeNull();
    expect(await screen.findByRole('switch', { name: 'Pause downloads' })).toBeInTheDocument();
  });

  it('an unavailable root says the disk is not connected and nothing was deleted', async () => {
    mockApi(routes(unavailable));
    mount();
    const row = (await screen.findByText('Saved files')).closest('li') as HTMLElement;
    expect(within(row).getByText('Not reachable')).toBeInTheDocument();
    expect(within(row).getByText('Disk not connected; nothing was deleted.')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'Use this disk' })).toBeInTheDocument();
  });

  it('adopt asks first and posts E51 only after the confirmation', async () => {
    const api = mockApi([
      ...routes(unavailable),
      {
        method: 'POST',
        path: '/api/storage/content/adopt',
        body: { kind: 'content', state: 'ok', free_bytes: 1, total_bytes: 2 },
      },
    ]);
    mount();
    const row = (await screen.findByText('Saved files')).closest('li') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: 'Use this disk' }));
    const dialog = await screen.findByRole('dialog', { name: 'Use this disk?' });
    expect(api.calls.some((c) => c.method === 'POST')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Use this disk' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.path === '/api/storage/content/adopt')).toBe(true));
  });

  it('cancelling the confirmation posts nothing', async () => {
    const api = mockApi(routes(unavailable));
    mount();
    const row = (await screen.findByText('Saved files')).closest('li') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: 'Use this disk' }));
    const dialog = await screen.findByRole('dialog', { name: 'Use this disk?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(api.calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('shows a 409 from adopt as a sentence', async () => {
    mockApi([
      ...routes(unavailable),
      {
        method: 'POST',
        path: '/api/storage/content/adopt',
        status: 409,
        body: problem('VALIDATION_FAILED', 409),
      },
    ]);
    mount();
    const row = (await screen.findByText('Saved files')).closest('li') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: 'Use this disk' }));
    const dialog = await screen.findByRole('dialog', { name: 'Use this disk?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Use this disk' }));
    expect(await within(dialog).findByRole('alert')).toBeInTheDocument();
  });

  it('an unadopted root is shown as ready, with no adopt button and no "needs confirming"', async () => {
    mockApi(
      routes(
        storageStatus({
          roots: [
            { kind: 'data', state: 'ok', free_bytes: 100, total_bytes: 200 },
            { kind: 'cache', state: 'ok', free_bytes: 100, total_bytes: 200 },
            { kind: 'content', state: 'unadopted', free_bytes: 100, total_bytes: 200 },
            { kind: 'backup', state: 'unadopted', free_bytes: 100, total_bytes: 200 },
          ],
        }),
      ),
    );
    mount();
    const row = (await screen.findByText('Saved files')).closest('li') as HTMLElement;
    expect(within(row).getByText('Ready, not used yet')).toBeInTheDocument();
    expect(within(row).queryByRole('button', { name: 'Use this disk' })).not.toBeInTheDocument();
    expect(screen.queryByText(/confirmed by the owner/)).not.toBeInTheDocument();
  });

  it('files_on_missing_disk tells the owner to connect the disk with their files instead', async () => {
    mockApi([
      ...routes(unavailable),
      {
        method: 'POST',
        path: '/api/storage/content/adopt',
        status: 409,
        body: problem('VALIDATION_FAILED', 409, { reason: 'files_on_missing_disk' }),
      },
    ]);
    mount();
    const row = (await screen.findByText('Saved files')).closest('li') as HTMLElement;
    await userEvent.click(within(row).getByRole('button', { name: 'Use this disk' }));
    const dialog = await screen.findByRole('dialog', { name: 'Use this disk?' });
    await userEvent.click(within(dialog).getByRole('button', { name: 'Use this disk' }));
    expect(
      await within(dialog).findByText(/The disk with your saved files is not connected/),
    ).toBeInTheDocument();
  });

  it('the Arabic name of the saved-files root is not the word for Profiles', async () => {
    mockApi(routes());
    mount('ar');
    expect(await screen.findByText('الملفات المحفوظة')).toBeInTheDocument();
  });

  it('the pause switch PUTs the whole E55 object', async () => {
    const api = mockApi([
      ...routes(),
      { method: 'PUT', path: '/api/settings/files', handler: ({ body }) => ({ body }) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('switch', { name: 'Pause downloads' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual(
      filesSettings({ downloads_paused: true }),
    );
  });

  it('saves the minimum free space and refuses a value outside 1..10000', async () => {
    const api = mockApi([
      ...routes(),
      { method: 'PUT', path: '/api/settings/files', handler: ({ body }) => ({ body }) },
    ]);
    mount();
    const field = await screen.findByLabelText('Keep free on the saved-files disk (GB)');
    await userEvent.clear(field);
    await userEvent.type(field, '0');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(screen.getByText('Enter a whole number from 1 to 10000.')).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'PUT')).toBe(false);
    await userEvent.clear(field);
    await userEvent.type(field, '50');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual(
      filesSettings({ content_min_free_gib: 50 }),
    );
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(routes(unavailable));
    const { container } = mount(language);
    await screen.findAllByRole('listitem');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('Settings screen and storage', () => {
  it('a member sees no storage section and sends no storage request', async () => {
    const { default: SettingsScreen } = await import('./SettingsScreen');
    const api = mockApi([
      { method: 'GET', path: '/api/me/settings', body: (await import('./settings.fixtures')).settingsBody() },
      { method: 'GET', path: '/api/profiles', body: { items: [owner, member] } },
      { method: 'GET', path: '/api/sources', body: { items: [] } },
    ]);
    renderWithProviders(<SettingsScreen />, { language: 'en', session: sessionFor(member) });
    await screen.findByRole('link', { name: /^Reading/ });
    expect(screen.queryByRole('link', { name: /^Storage and backup/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /^Import files/ })).not.toBeInTheDocument();
    expect(api.calls.some((c) => c.path.startsWith('/api/storage'))).toBe(false);
  });
});

describe('StorageSection: ui-refresh review fixes', () => {
  it('usage bars use the muted fill, never the accent (F2)', async () => {
    mockApi(routes());
    mount();
    const fills = await screen.findAllByRole('listitem');
    const bar = fills[0]?.querySelector('.os-fill') as HTMLElement;
    expect(bar.className).toContain('bg-text-muted');
    expect(bar.className).not.toContain('bg-accent');
  });

  it('saving the free-space floor confirms inline on the Save button, with no toast (F1)', async () => {
    mockApi([...routes(), { method: 'PUT', path: '/api/settings/files', handler: ({ body }) => ({ body }) }]);
    mount();
    const field = await screen.findByLabelText('Keep free on the saved-files disk (GB)');
    await userEvent.clear(field);
    await userEvent.type(field, '50');
    const button = screen.getByRole('button', { name: 'Save' });
    await userEvent.click(button);
    await vi.waitFor(() => expect(button.querySelector('[aria-live="polite"]')).toHaveTextContent('Saved'));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('the pause switch is the shared SwitchControl, named by the row label (D5)', async () => {
    mockApi(routes());
    mount();
    const sw = await screen.findByRole('switch', { name: 'Pause downloads' });
    expect(sw).toHaveClass('os-press');
    expect(sw).toHaveClass('min-h-11');
  });

  it('calls the group Download limits in both languages (F4)', async () => {
    mockApi(routes());
    const { unmount } = mount();
    expect(await screen.findByRole('heading', { name: 'Download limits' })).toBeInTheDocument();
    unmount();
    mount('ar');
    expect(await screen.findByRole('heading', { name: 'حدود التنزيل' })).toBeInTheDocument();
  });
});
