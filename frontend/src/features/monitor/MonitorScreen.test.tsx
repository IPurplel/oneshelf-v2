import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Monitor, MonitorAccount } from '../../api/types';
import {
  friend,
  type MockRoute,
  member,
  mockApi,
  otherPin,
  owner,
  problem,
  randomPin,
  renderWithProviders,
  sessionFor,
} from '../../test';
import { axeViolations } from '../../test/axe';
import MonitorScreen from './MonitorScreen';

const GiB = 1024 ** 3;
const account = (over: Partial<MonitorAccount> = {}): MonitorAccount => ({
  id: friend.id,
  name: friend.name,
  avatar: friend.avatar,
  color: friend.color,
  username: 'fahd',
  is_owner: false,
  created_at: friend.created_at,
  added_people: 3,
  devices: 2,
  last_active_at: '2026-12-23T04:00:00Z',
  files: 40,
  used_bytes: 5 * GiB,
  downloads_24h: 12,
  active_downloads: 4,
  storage_gib: null,
  downloads_per_day: null,
  downloads_blocked: false,
  suspended: false,
  ...over,
});
const monitor = (over: Partial<Monitor> = {}): Monitor => ({
  now: '2026-12-23T05:00:00Z',
  disk_free_bytes: 640 * GiB,
  disk_total_bytes: 931 * GiB,
  saved_bytes: 30 * GiB,
  others_bytes: 5 * GiB,
  downloads_paused: false,
  defaults: { storage_gib: 20, downloads_per_day: 100, others_total_gib: 200 },
  accounts: [
    account({ id: owner.id, name: owner.name, is_owner: true, added_people: 0, used_bytes: 25 * GiB }),
    account(),
  ],
  deleted_accounts: { files: 0, bytes: 0 },
  ...over,
});
const opened = (over: Partial<Monitor> = {}): MockRoute => ({
  method: 'GET',
  path: '/api/monitor',
  body: monitor(over),
});
const mount = (language: 'ar' | 'en' = 'en', session = sessionFor(owner)) =>
  renderWithProviders(<MonitorScreen />, { language, session, route: '/monitor' });
const row = async (name = friend.name) => (await screen.findByText(name)).closest('li') as HTMLElement;
const manage = async () => {
  await userEvent.click(within(await row()).getByRole('button', { name: /^Manage / }));
  return screen.findByRole('dialog');
};

describe('MonitorScreen', () => {
  it('does not exist for anyone but the owner, and asks the server nothing', () => {
    const api = mockApi([]);
    mount('en', sessionFor(member));
    expect(screen.queryByText('Monitoring')).toBeNull();
    expect(screen.getByText('This page does not exist')).toBeInTheDocument();
    expect(api.calls).toEqual([]);
  });

  it('asks for the PIN before showing anything, and a wrong one says so', async () => {
    const pin = randomPin();
    let open = false;
    const api = mockApi([
      {
        method: 'GET',
        path: '/api/monitor',
        handler: () => (open ? { body: monitor() } : { status: 401, body: problem('MONITOR_LOCKED', 401) }),
      },
      {
        method: 'POST',
        path: '/api/monitor/unlock',
        handler: ({ body }) => {
          open = (body as { pin: string }).pin === pin;
          return open
            ? { status: 204 }
            : { status: 401, body: problem('PIN_INVALID', 401, { attempts_left: 4 }) };
        },
      },
    ]);
    const { queryClient } = mount();
    const field = await screen.findByLabelText('Owner PIN');
    expect(screen.queryByText(friend.name)).toBeNull();
    await userEvent.type(field, otherPin(pin));
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    expect(await screen.findByText('Wrong PIN. 4 tries left.')).toBeInTheDocument();
    await userEvent.type(field, pin);
    await userEvent.click(screen.getByRole('button', { name: 'Open' }));
    expect(await screen.findByText(friend.name)).toBeInTheDocument();
    expect(api.calls.filter((c) => c.path.endsWith('/unlock'))).toHaveLength(2);
    const kept = queryClient.getMutationCache().getAll();
    expect(JSON.stringify(kept.map((m) => m.state.variables ?? null))).not.toContain(pin);
  });

  it('shows the disk, and per account the space, downloads and people as a number', async () => {
    mockApi([opened()]);
    const { container } = mount();
    const item = within(await row());
    expect(item.getByText('5 GB of 20 GB')).toBeInTheDocument();
    expect(item.getByText('12 of 100')).toBeInTheDocument();
    expect(item.getByText(/Added 3 people/)).toBeInTheDocument();
    expect(item.getByText(/2 devices/)).toBeInTheDocument();
    expect(screen.getByText('640 GB')).toBeInTheDocument();
    expect(screen.getByText('5 GB of 200 GB')).toBeInTheDocument();
    expect(within(await row(owner.name)).queryByRole('button')).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('says in words when an account is stopped or full', async () => {
    mockApi([
      opened({
        accounts: [
          account({ id: 'a', name: 'سعد', used_bytes: 20 * GiB }),
          account({ id: 'b', name: 'ليلى', downloads_24h: 7, downloads_per_day: 7 }),
          account({ id: 'c', name: 'ماجد', suspended: true, downloads_blocked: true }),
          account({ id: 'd', name: 'نورة', downloads_blocked: true }),
        ],
      }),
    ]);
    mount();
    expect(within(await row('سعد')).getByText('Space limit reached')).toBeInTheDocument();
    expect(within(await row('ليلى')).getByText('Daily limit reached')).toBeInTheDocument();
    expect(within(await row('ماجد')).getByText('Account suspended')).toBeInTheDocument();
    expect(within(await row('نورة')).getByText('Downloads stopped')).toBeInTheDocument();
  });

  it('saves limits typed with Arabic digits; empty means the general limit', async () => {
    const api = mockApi([
      opened({ accounts: [account({ downloads_per_day: 30 })] }),
      { method: 'PUT', path: `/api/monitor/accounts/${friend.id}`, handler: ({ body }) => ({ body }) },
    ]);
    mount();
    const dialog = within(await manage());
    await userEvent.type(dialog.getByLabelText('Space in GB'), '٥');
    await userEvent.clear(dialog.getByLabelText('Downloads in 24 hours'));
    await userEvent.click(dialog.getByRole('switch', { name: 'Stop downloads' }));
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
        storage_gib: 5,
        downloads_per_day: null,
        downloads_blocked: true,
        suspended: false,
      }),
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('refuses a limit that is not a whole number', async () => {
    const api = mockApi([opened()]);
    mount();
    const dialog = within(await manage());
    await userEvent.type(dialog.getByLabelText('Space in GB'), '2.5');
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }));
    expect(await dialog.findByText('Enter a whole number from 0 to 100,000.')).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'PUT')).toBe(false);
  });

  it('cancels what an account has waiting', async () => {
    const api = mockApi([
      opened(),
      {
        method: 'POST',
        path: `/api/monitor/accounts/${friend.id}/cancel-downloads`,
        body: { cancelled: 4 },
      },
    ]);
    mount();
    const dialog = within(await manage());
    await userEvent.click(dialog.getByRole('button', { name: 'Cancel waiting downloads' }));
    await waitFor(() => expect(api.calls.some((c) => c.path.endsWith('/cancel-downloads'))).toBe(true));
  });

  it('deletes saved files only after a confirmation, and keeps asking until none remain', async () => {
    let left = 40;
    const api = mockApi([
      opened(),
      {
        method: 'POST',
        path: `/api/monitor/accounts/${friend.id}/delete-files`,
        handler: () => {
          left -= 20;
          return { body: { deleted: 20, remaining: left } };
        },
      },
    ]);
    mount();
    const sheet = within(await manage());
    await userEvent.click(sheet.getByRole('button', { name: 'Delete the files they saved' }));
    const dialog = await screen.findByRole('dialog', { name: /^Delete files saved by / });
    expect(within(dialog).getByText(/40 files \(5 GB\).*reading progress stay/)).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'POST')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete files' }));
    await waitFor(() => expect(api.calls.filter((c) => c.method === 'POST')).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('files of removed accounts can be deleted too', async () => {
    const api = mockApi([
      opened({ deleted_accounts: { files: 9, bytes: GiB } }),
      {
        method: 'POST',
        path: '/api/monitor/deleted-accounts/delete-files',
        body: { deleted: 9, remaining: 0 },
      },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Delete them' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete files' }));
    await waitFor(() => expect(api.calls.some((c) => c.path.includes('deleted-accounts'))).toBe(true));
  });

  it('changes the general limits', async () => {
    const api = mockApi([
      opened(),
      { method: 'PUT', path: '/api/monitor/defaults', handler: ({ body }) => ({ body }) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Change' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'General limits' }));
    const total = dialog.getByLabelText('Everyone but you together, in GB');
    await userEvent.clear(total);
    await userEvent.type(total, '300');
    await userEvent.click(dialog.getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
        storage_gib: 20,
        downloads_per_day: 100,
        others_total_gib: 300,
      }),
    );
  });

  it('locking hides everything again', async () => {
    let open = true;
    mockApi([
      {
        method: 'GET',
        path: '/api/monitor',
        handler: () => (open ? { body: monitor() } : { status: 401, body: problem('MONITOR_LOCKED', 401) }),
      },
      {
        method: 'POST',
        path: '/api/monitor/lock',
        handler: () => {
          open = false;
          return { status: 204 };
        },
      },
    ]);
    const { container } = mount('ar');
    await userEvent.click(await screen.findByRole('button', { name: 'أقفل الآن' }));
    expect(await screen.findByLabelText('رمز صاحب الخادم')).toBeInTheDocument();
    expect(screen.queryByText(friend.name)).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });
});
