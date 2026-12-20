import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { backupList, filesSettings, storageStatus } from './files.fixtures';
import SettingsScreen from './SettingsScreen';
import { settingsBody, webtoon } from './settings.fixtures';

const common = (filter = ['safe', 'suggestive']) => [
  {
    method: 'GET' as const,
    path: '/api/me/settings',
    body: settingsBody({ content_filter: { mangadex: filter as never } }),
  },
  { method: 'GET' as const, path: '/api/profiles', body: { items: [owner, member] } },
  { method: 'GET' as const, path: '/api/sources', body: { items: sources } },
  { method: 'GET' as const, path: '/api/storage', body: storageStatus() },
  { method: 'GET' as const, path: '/api/settings/files', body: filesSettings() },
  { method: 'GET' as const, path: '/api/backups', body: backupList() },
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
];
const ownerRoutes = common();
const mount = (profile = owner, language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<SettingsScreen />, {
    path: '/settings',
    route: '/settings',
    language,
    session: sessionFor(profile),
    routes: [{ path: '/profiles', element: <p>picker reached</p> }],
  });

describe('SettingsScreen', () => {
  it('shows the owner every section', async () => {
    mockApi(ownerRoutes);
    mount();
    for (const name of [
      'My profile',
      'Reading',
      'Security',
      'Profiles',
      'Sources',
      'Storage and backup',
      'Import files',
    ]) {
      expect(await screen.findByRole('heading', { name })).toBeInTheDocument();
    }
  });

  it.each([
    ['owner', owner],
    ['member', member],
  ])('%s gets a link to the downloads screen', async (_n, profile) => {
    mockApi(common(['safe']));
    mount(profile);
    const link = await screen.findByRole('link', { name: 'Downloads' });
    expect(link).toHaveAttribute('href', '/downloads');
  });

  it.each([
    ['owner', owner],
    ['member', member],
  ])('%s reaches the Following list from Settings (O-24)', async (_n, profile) => {
    mockApi(common(['safe']));
    mount(profile);
    const link = await screen.findByRole('link', { name: 'Following' });
    expect(link).toHaveAttribute('href', '/following');
  });

  it('hides the owner sections from a member, who sees the filter read-only', async () => {
    mockApi(common(['safe']));
    mount(member);
    expect(await screen.findByRole('heading', { name: 'Reading' })).toBeInTheDocument();
    for (const name of ['Security', 'Profiles', 'Sources']) {
      expect(screen.queryByRole('heading', { name })).not.toBeInTheDocument();
    }
    expect(await screen.findByText('⁨سارة⁩ sets the content settings for this profile.')).toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: 'Safe' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /content filter/i })).not.toBeInTheDocument();
  });

  it('saves my profile with PATCH /api/me and updates the session', async () => {
    const updated = { ...member, name: 'Omar K' };
    const a = mockApi([...common(['safe']), { method: 'PATCH', path: '/api/me', body: updated }]);
    const view = mount(member);
    const name = await screen.findByLabelText('Name');
    await userEvent.clear(name);
    await userEvent.type(name, 'Omar K');
    await userEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(a.calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({
      name: 'Omar K',
      ui_language: 'en',
    });
    await vi.waitFor(() =>
      expect((view.queryClient.getQueryData(['session']) as { profile: { name: string } }).profile.name).toBe(
        'Omar K',
      ),
    );
  });

  it('shows a taken name inline', async () => {
    mockApi([
      ...common(['safe']),
      { method: 'PATCH', path: '/api/me', status: 409, body: problem('PROFILE_NAME_TAKEN', 409) },
    ]);
    mount(member);
    await userEvent.click(await screen.findByRole('button', { name: 'Save changes' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Another profile already has this name');
  });

  it('the device-local appearance control sits in its own "This device" section, not in the profile form', async () => {
    mockApi(common(['safe']));
    mount(member);
    const device = (await screen.findByRole('heading', { name: 'This device' })).closest(
      'section',
    ) as HTMLElement;
    expect(within(device).getByRole('radiogroup', { name: 'Appearance' })).toBeInTheDocument();
    const profile = screen.getByRole('heading', { name: 'My profile' }).closest('section') as HTMLElement;
    expect(within(profile).queryByRole('radiogroup', { name: 'Appearance' })).not.toBeInTheDocument();
  });

  it('every field label uses one style (strong), including Language, Appearance and "Or two letters"', async () => {
    mockApi(common(['safe']));
    mount(member);
    await screen.findByRole('heading', { name: 'This device' });
    for (const text of ['Name', 'Avatar', 'Colour', 'Or two letters', 'Language', 'Appearance']) {
      const label = screen.getAllByText(new RegExp(`^${text}`))[0];
      expect(label, text).toHaveClass('font-medium');
      expect(label, text).not.toHaveClass('text-text-muted');
    }
  });

  it('theme choice is stored', async () => {
    mockApi(common(['safe']));
    mount(member);
    await userEvent.click(await screen.findByRole('radio', { name: 'Dark' }));
    expect(localStorage.getItem('oneshelf.theme')).toBe('dark');
  });

  it('content languages: patches E12 and needs at least one', async () => {
    const a = mockApi([
      ...common(['safe']),
      {
        method: 'PATCH',
        path: '/api/me/settings',
        handler: ({ body }) => ({ body: settingsBody({ ...(body as object) }) }),
      },
    ]);
    mount(member);
    await userEvent.click(await screen.findByRole('checkbox', { name: 'French' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(a.calls.find((c) => c.method === 'PATCH')?.body).toEqual({
      content_languages: ['ar', 'en', 'fr'],
    });
  });

  it('the profiles section lists profiles and offers Content filter on every row incl. the owner', async () => {
    mockApi(ownerRoutes);
    mount();
    const section = (await screen.findByRole('heading', { name: 'Profiles' })).closest(
      'section',
    ) as HTMLElement;
    const rows = await within(section).findAllByRole('listitem');
    expect(rows).toHaveLength(2);
    for (const row of rows) {
      await userEvent.click(within(row).getByRole('button', { name: /Actions for/ }));
      expect(screen.getByRole('menuitem', { name: 'Content settings' })).toBeInTheDocument();
      expect(screen.queryByRole('menuitem', { name: 'Delete profile' }) === null).toBe(row === rows[0]);
      await userEvent.keyboard('{Escape}');
    }
    expect(within(rows[0] as HTMLElement).getByText('Server owner · protected by a PIN')).toBeInTheDocument();
  });

  it('delete asks first and says what is deleted', async () => {
    const a = mockApi([
      ...ownerRoutes,
      { method: 'DELETE', path: `/api/profiles/${member.id}`, status: 204 },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Actions for Omar' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Delete profile' }));
    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText('Their shelf and progress are deleted. Books and downloads stay.'),
    ).toBeInTheDocument();
    expect(a.calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete profile' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'DELETE')).toBe(true));
  });

  it('adds a profile', async () => {
    const a = mockApi([
      ...ownerRoutes,
      { method: 'POST', path: '/api/profiles', status: 201, body: { ...member, id: 'p-new', name: 'Lina' } },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New profile' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Lina');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Create profile' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'POST')).toBe(true));
    expect(a.calls.find((c) => c.method === 'POST')?.body).toMatchObject({ name: 'Lina' });
  });

  it('source toggle sends E19 with no ratings field', async () => {
    const a = mockApi([
      ...ownerRoutes,
      {
        method: 'PATCH',
        path: '/api/sources/gutenberg',
        handler: ({ body }) => ({ body: { ...sources[3], ...(body as object) } }),
      },
    ]);
    mount();
    const row = (await screen.findByRole('heading', { name: 'Project Gutenberg' })).closest(
      'li',
    ) as HTMLElement;
    await userEvent.click(within(row).getByRole('switch', { name: 'Project Gutenberg: Enabled' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(a.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ enabled: false });
  });

  it('shows an unavailable source with its reason, MangaDex data saver, and rebuild for Gutenberg', async () => {
    const down = sources.map((s) =>
      s.id === 'noorbook'
        ? { ...s, status: 'unavailable' as const, status_detail: 'The site blocks automated access' }
        : s,
    );
    const a = mockApi([
      { method: 'GET', path: '/api/sources', body: { items: down } },
      ...common(),
      {
        method: 'PATCH',
        path: '/api/sources/mangadex',
        handler: ({ body }) => ({
          body: { ...sources[1], settings: (body as { settings: object }).settings },
        }),
      },
      {
        method: 'POST',
        path: '/api/sources/gutenberg/catalog/rebuild',
        status: 202,
        body: { status: 'building' },
      },
    ]);
    mount();
    expect(await screen.findByText('Not reachable from this server')).toBeInTheDocument();
    expect(screen.getByText('The site blocks automated access')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('switch', { name: 'Data saver: smaller page images' }));
    await vi.waitFor(() =>
      expect(a.calls.find((c) => c.path === '/api/sources/mangadex')?.body).toEqual({
        settings: { data_saver: true },
      }),
    );
    await userEvent.click(screen.getByRole('button', { name: 'Rebuild the catalogue' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.path.endsWith('/catalog/rebuild'))).toBe(true));
  });

  it('Switch profile ends the session', async () => {
    mockApi([...common(['safe']), { method: 'DELETE', path: '/api/session', status: 204 }]);
    mount(member);
    await userEvent.click(await screen.findByRole('button', { name: 'Switch profile' }));
    expect(await screen.findByText('picker reached')).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('renders for the owner in %s and passes axe', async (language) => {
    mockApi(ownerRoutes);
    const { container } = mount(owner, language);
    await screen.findByRole('heading', { name: language === 'ar' ? 'المصادر' : 'Sources' });
    await screen.findAllByRole('switch');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('shows a member how WEBTOON opens, read-only, and nothing else about sources', async () => {
    mockApi([
      ...common(['safe']).filter((r) => r.path !== '/api/sources'),
      { method: 'GET', path: '/api/sources', body: { items: [...sources, webtoon] } },
    ]);
    mount(member);
    expect(await screen.findByRole('heading', { name: 'Sources' })).toBeInTheDocument();
    expect(screen.getByText('Chapter list')).toBeInTheDocument();
    const section = screen.getByRole('heading', { name: 'Sources' }).closest('section') as HTMLElement;
    expect(within(section).queryByRole('radio')).not.toBeInTheDocument();
  });

  it('opens the hidden-sources picker from a profile row (E45)', async () => {
    mockApi([
      ...ownerRoutes,
      { method: 'GET', path: `/api/profiles/${member.id}/hidden-sources`, body: { source_ids: [] } },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Actions for Omar' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Hidden sources' }));
    const dialog = await screen.findByRole('dialog', { name: 'Sources for Omar' });
    expect(await within(dialog).findAllByRole('checkbox')).toHaveLength(sources.length);
  });
});
