import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DESKTOP } from '../../lib/useMediaQuery';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { backupList, filesSettings, storageStatus } from './files.fixtures';
import { SettingGroup, SettingRow } from './SettingRow';
import SettingsScreen from './SettingsScreen';
import { settingsBody, webtoon } from './settings.fixtures';

const common = (filter = ['safe', 'suggestive']) => [
  {
    method: 'GET' as const,
    path: '/api/me/settings',
    body: settingsBody({ content_filter: { mangadex: filter as never } }),
  },
  { method: 'GET' as const, path: '/api/session', body: sessionFor(owner) },
  { method: 'GET' as const, path: '/api/profiles', body: { items: [owner, member] } },
  { method: 'GET' as const, path: '/api/people', body: { items: [owner, member] } },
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
/** The test environment's own matchMedia is not a phone, so pin the viewport explicitly. */
const viewport = (desktop: boolean) =>
  vi.spyOn(window, 'matchMedia').mockImplementation(
    (query: string) =>
      ({
        matches: desktop && query === DESKTOP,
        media: query,
        addEventListener() {},
        removeEventListener() {},
      }) as unknown as MediaQueryList,
  );
const useDesktop = () => viewport(true);
beforeEach(() => {
  viewport(false);
});
const mount = (profile = owner, language: 'ar' | 'en' = 'en', route = '/settings') =>
  renderWithProviders(<SettingsScreen />, {
    path: '/settings/:section?',
    route,
    language,
    session: sessionFor(profile),
    routes: [{ path: '/profiles', element: <p>picker reached</p> }],
  });
/** Controls live behind a per-source disclosure ("Settings for <source>"): open the row first. */
const openSource = async (name: string) => {
  await userEvent.click(await screen.findByRole('button', { name: new RegExp(`^Settings for \\W*${name}`) }));
};
/** A profile's actions live in its '⋯' menu. */
const chooseAction = async (profileName: string, item: string) => {
  await userEvent.click(await screen.findByRole('button', { name: `Actions for ${profileName}` }));
  await userEvent.click(screen.getByRole('menuitem', { name: item }));
};
const here = (view: ReturnType<typeof mount>) => view.router.state.location;

describe('Settings hub', () => {
  it('groups the owner index: You, Household, Server, Shortcuts', async () => {
    mockApi(ownerRoutes);
    mount();
    for (const name of ['You', 'Household', 'Server', 'Shortcuts'])
      expect(await screen.findByRole('heading', { name })).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Settings sections' });
    for (const [name, href] of [
      ['My profile', '/settings/profile'],
      ['Appearance', '/settings/appearance'],
      ['Reading', '/settings/reading'],
      ['Profiles', '/settings/profiles'],
      ['Security', '/settings/security'],
      ['Sources', '/settings/sources'],
      ['Storage and backup', '/settings/storage'],
      ['Import files', '/settings/import'],
      ['Downloads', '/downloads'],
      ['Following', '/following'],
    ] as const)
      expect(within(nav).getByRole('link', { name: new RegExp(`^${name}`) })).toHaveAttribute('href', href);
  });

  it('on a phone /settings is only the index', async () => {
    mockApi(ownerRoutes);
    mount();
    await screen.findByRole('heading', { name: 'You' });
    expect(screen.queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Name')).not.toBeInTheDocument();
  });

  it('hides the owner groups from a member and Sources unless a source has a choice', async () => {
    mockApi(common(['safe']));
    mount(member);
    await screen.findByRole('heading', { name: 'You' });
    for (const name of ['Household', 'Server'])
      expect(screen.queryByRole('heading', { name })).not.toBeInTheDocument();
    for (const name of ['Profiles', 'Security', 'Sources', 'Storage and backup', 'Import files'])
      expect(screen.queryByRole('link', { name: new RegExp(`^${name}`) })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Downloads' })).toHaveAttribute('href', '/downloads');
    expect(screen.getByRole('link', { name: 'Following' })).toHaveAttribute('href', '/following');
  });

  it('a member sees none of the owner-only section links', async () => {
    mockApi(common(['safe']));
    mount(member);
    const nav = await screen.findByRole('navigation', { name: 'Settings sections' });
    for (const href of ['/settings/profiles', '/settings/security', '/settings/storage', '/settings/import'])
      expect(nav.querySelector(`a[href="${href}"]`)).toBeNull();
  });

  it('shows a member Sources, read-only, when a source offers a choice', async () => {
    mockApi([
      ...common(['safe']).filter((r) => r.path !== '/api/sources'),
      { method: 'GET', path: '/api/sources', body: { items: [...sources, webtoon] } },
    ]);
    mount(member, 'en', '/settings/sources');
    expect(await screen.findByRole('heading', { name: 'Sources' })).toBeInTheDocument();
    expect(screen.getByText('Chapter list')).toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  });

  it('opens a section from its row, with a back link to the index', async () => {
    mockApi(ownerRoutes);
    const view = mount();
    await userEvent.click(await screen.findByRole('link', { name: /^Reading/ }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Reading' })).toBeInTheDocument();
    expect(here(view).pathname).toBe('/settings/reading');
    await userEvent.click(screen.getByRole('link', { name: 'Settings' }));
    expect(here(view).pathname).toBe('/settings');
  });

  it('redirects /settings#profiles to /settings/profiles', async () => {
    mockApi(ownerRoutes);
    const view = mount(owner, 'en', '/settings#profiles');
    expect(await screen.findByRole('heading', { name: 'Profiles' })).toBeInTheDocument();
    expect(here(view).pathname).toBe('/settings/profiles');
  });

  it('maps the old #device anchor to Appearance', async () => {
    mockApi(ownerRoutes);
    const view = mount(owner, 'en', '/settings#device');
    await screen.findByRole('heading', { name: 'Appearance' });
    expect(here(view).pathname).toBe('/settings/appearance');
  });

  it('sends an unknown section to the index', async () => {
    mockApi(ownerRoutes);
    const view = mount(owner, 'en', '/settings/nope');
    await screen.findByRole('heading', { name: 'You' });
    expect(here(view).pathname).toBe('/settings');
  });

  it('sends a member who opens an owner section to the index', async () => {
    mockApi(common(['safe']));
    const view = mount(member, 'en', '/settings/security');
    await screen.findByRole('heading', { name: 'You' });
    expect(here(view).pathname).toBe('/settings');
  });

  it('desktop: two panes, current row marked, summaries hidden, /settings opens My profile', async () => {
    useDesktop();
    mockApi(ownerRoutes);
    mount();
    const nav = await screen.findByRole('navigation', { name: 'Settings sections' });
    const current = within(nav).getByRole('link', { name: 'My profile' });
    expect(current).toHaveAttribute('aria-current', 'page');
    expect(within(nav).getByRole('link', { name: 'Reading' })).not.toHaveAttribute('aria-current');
    expect(await screen.findByLabelText('Name')).toBeInTheDocument();
    expect(within(nav).queryByText('2 profiles')).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Settings' })).not.toBeInTheDocument();
  });

  it('shows one muted summary line per row when the data is there', async () => {
    mockApi(ownerRoutes);
    mount();
    const nav = await screen.findByRole('navigation', { name: 'Settings sections' });
    const row = (name: RegExp) => within(nav).getByRole('link', { name });
    expect(await within(row(/^My profile/)).findByText(/Arabic/)).toBeInTheDocument();
    expect(within(row(/^Appearance/)).getByText('Match the device')).toBeInTheDocument();
    expect(await within(row(/^Reading/)).findByText('Arabic, English')).toBeInTheDocument();
    expect(await within(row(/^Profiles/)).findByText('2 profiles')).toBeInTheDocument();
    const working = sources.filter((s) => s.status === 'ok').length;
    expect(
      await within(row(/^Sources/)).findByText(`${working} of ${sources.length} working`),
    ).toBeInTheDocument();
    expect(await within(row(/^Storage and backup/)).findByText(/free$/)).toBeInTheDocument();
  });

  it('shows no summary line for data that has not loaded', async () => {
    mockApi([
      ...ownerRoutes.filter((r) => r.path !== '/api/people'),
      { method: 'GET', path: '/api/people', status: 500, body: problem('INTERNAL', 500) },
    ]);
    mount();
    const nav = await screen.findByRole('navigation', { name: 'Settings sections' });
    expect(await within(nav).findByText('Arabic, English')).toBeInTheDocument();
    expect(within(nav).queryByText(/profiles$/)).not.toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('renders the owner index in %s and passes axe', async (language) => {
    mockApi(ownerRoutes);
    const { container } = mount(owner, language);
    await screen.findByRole('heading', { name: language === 'ar' ? 'لك' : 'You' });
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('Settings sections', () => {
  it('saves my profile with PATCH /api/me and updates the session', async () => {
    const updated = { ...member, name: 'Omar K' };
    const a = mockApi([...common(['safe']), { method: 'PATCH', path: '/api/me', body: updated }]);
    const view = mount(member, 'en', '/settings/profile');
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

  it('profile fields have visible labels above them (S-15)', async () => {
    mockApi(common(['safe']));
    mount(member, 'en', '/settings/profile');
    const input = await screen.findByLabelText('Name');
    const label = screen.getAllByText('Name').find((el) => el.tagName === 'LABEL') as HTMLElement;
    expect(label).toBeVisible();
    expect(label.getAttribute('for')).toBe(input.id);
    expect(input).not.toHaveAttribute('placeholder', 'Name');
    expect(label.compareDocumentPosition(input) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('shows a taken name inline', async () => {
    mockApi([
      ...common(['safe']),
      { method: 'PATCH', path: '/api/me', status: 409, body: problem('PROFILE_NAME_TAKEN', 409) },
    ]);
    mount(member, 'en', '/settings/profile');
    await userEvent.click(await screen.findByRole('button', { name: 'Save changes' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Another profile already has this name');
  });

  it('Switch profile ends the session', async () => {
    mockApi([...common(['safe']), { method: 'DELETE', path: '/api/session', status: 204 }]);
    mount(member, 'en', '/settings/profile');
    await userEvent.click(await screen.findByRole('button', { name: 'Switch profile' }));
    expect(await screen.findByText('picker reached')).toBeInTheDocument();
  });

  it('theme choice is stored', async () => {
    mockApi(common(['safe']));
    mount(member, 'en', '/settings/appearance');
    await userEvent.click(await screen.findByRole('radio', { name: 'Dark' }));
    expect(localStorage.getItem('oneshelf.theme')).toBe('dark');
  });

  it('a member sees the content filter read-only under Reading', async () => {
    mockApi(common(['safe']));
    mount(member, 'en', '/settings/reading');
    expect(await screen.findByText('⁨سارة⁩ sets the content settings for this profile.')).toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: 'Safe' })).not.toBeInTheDocument();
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
    mount(member, 'en', '/settings/reading');
    const french = await screen.findByRole('button', { name: 'French' });
    expect(french).toHaveAttribute('aria-pressed', 'false');
    await userEvent.click(french);
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(a.calls.find((c) => c.method === 'PATCH')?.body).toEqual({
      content_languages: ['ar', 'en', 'fr'],
    });
  });

  it('the profiles section lists profiles and offers Content filter on every row incl. the owner', async () => {
    mockApi(ownerRoutes);
    mount(owner, 'en', '/settings/profiles');
    const main = await screen.findByRole('region', { name: 'Profiles' });
    const rows = await within(main).findAllByRole('listitem');
    expect(rows).toHaveLength(2);
    for (const row of rows) {
      await userEvent.click(within(row).getByRole('button', { name: /Actions for/ }));
      expect(screen.getByRole('menuitem', { name: 'Content settings' })).toBeInTheDocument();
      if (row === rows[0])
        expect(screen.queryByRole('menuitem', { name: 'Delete profile' })).not.toBeInTheDocument();
      await userEvent.keyboard('{Escape}');
    }
    expect(within(rows[0] as HTMLElement).getByText('Server owner, protected by a PIN')).toBeInTheDocument();
  });

  it('delete asks first and says what is deleted', async () => {
    const a = mockApi([
      ...ownerRoutes,
      // a profile change may be your own: the session is read again
      { method: 'GET', path: '/api/session', body: sessionFor(owner) },
      { method: 'DELETE', path: `/api/profiles/${member.id}`, status: 204 },
    ]);
    mount(owner, 'en', '/settings/profiles');
    await chooseAction('Omar', 'Delete profile');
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
      // a profile change may be your own: the session is read again
      { method: 'GET', path: '/api/session', body: sessionFor(owner) },
      { method: 'POST', path: '/api/profiles', status: 201, body: { ...member, id: 'p-new', name: 'Lina' } },
    ]);
    mount(owner, 'en', '/settings/profiles');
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
    mount(owner, 'en', '/settings/sources');
    await openSource('Project Gutenberg');
    await userEvent.click(await screen.findByRole('switch', { name: 'Project Gutenberg: Enabled' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(a.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ enabled: false });
  });

  it.each([
    ['en', 'The site turned down the connection from this server.'],
    ['ar', 'رفض الموقع الاتصال من هذا الخادم.'],
  ] as const)('says that the site refused the server (%s)', async (language, text) => {
    const down = sources.map((s) =>
      s.id === 'noorbook' ? { ...s, status: 'unavailable' as const, status_detail: 'refused' } : s,
    );
    mockApi([{ method: 'GET', path: '/api/sources', body: { items: down } }, ...common()]);
    mount(owner, language, '/settings/sources');
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it('shows an unavailable source with its reason, MangaDex data saver, and rebuild for Gutenberg', async () => {
    const down = sources.map((s) =>
      s.id === 'noorbook' ? { ...s, status: 'unavailable' as const, status_detail: 'tls' } : s,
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
    mount(owner, 'en', '/settings/sources');
    expect(await screen.findByText('Not reachable from this server')).toBeInTheDocument();
    expect(screen.getByText(/The secure connection is cut before it opens/)).toBeInTheDocument();
    await openSource('MangaDex');
    await userEvent.click(await screen.findByRole('switch', { name: 'Data saver: smaller page images' }));
    await vi.waitFor(() =>
      expect(a.calls.find((c) => c.path === '/api/sources/mangadex')?.body).toEqual({
        settings: { data_saver: true },
      }),
    );
    await openSource('Project Gutenberg');
    await userEvent.click(await screen.findByRole('button', { name: 'Rebuild the catalogue' }));
    await vi.waitFor(() => expect(a.calls.some((c) => c.path.endsWith('/catalog/rebuild'))).toBe(true));
  });

  it('rebuilds the catalogue of another source that keeps one, and only offers it there', async () => {
    const scp = sources.filter((s) => s.id === 'gutenberg').map((s) => ({ ...s, id: 'scp', name: 'SCP' }));
    const a = mockApi([
      { method: 'GET', path: '/api/sources', body: { items: [...sources, ...scp] } },
      ...common(),
      {
        method: 'POST',
        path: '/api/sources/scp/catalog/rebuild',
        status: 202,
        body: { status: 'building' },
      },
    ]);
    mount(owner, 'en', '/settings/sources');
    await openSource('MangaDex');
    expect(screen.queryByRole('button', { name: 'Rebuild the catalogue' })).not.toBeInTheDocument();
    await openSource('SCP');
    await userEvent.click(await screen.findByRole('button', { name: 'Rebuild the catalogue' }));
    await vi.waitFor(() =>
      expect(a.calls.some((c) => c.path === '/api/sources/scp/catalog/rebuild')).toBe(true),
    );
  });

  it('opens the hidden-sources picker from a profile row (E45)', async () => {
    mockApi([
      ...ownerRoutes,
      { method: 'GET', path: `/api/profiles/${member.id}/hidden-sources`, body: { source_ids: [] } },
    ]);
    mount(owner, 'en', '/settings/profiles');
    await chooseAction('Omar', 'Hidden sources');
    const dialog = await screen.findByRole('dialog', { name: 'Sources for Omar' });
    expect(await within(dialog).findAllByRole('checkbox')).toHaveLength(sources.length);
  });

  it.each(['ar', 'en'] as const)('renders the owner Sources page in %s and passes axe', async (language) => {
    mockApi(ownerRoutes);
    const { container } = mount(owner, language, '/settings/sources');
    await screen.findByRole('heading', { name: 'Project Gutenberg' });
    // the disclosure label is translated, so open the first row by its aria-expanded state
    const toggles = container.querySelectorAll('button[aria-expanded="false"][aria-controls]');
    await userEvent.click(toggles[0] as HTMLElement);
    await screen.findAllByRole('switch');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('Settings layout fixes (review E1-E3)', () => {
  it('E1: a row keeps its control beside the label at every width; stack drops it under', () => {
    const { container } = renderWithProviders(
      <SettingGroup title="G">
        <SettingRow label="Switch row">
          <button type="button">on</button>
        </SettingRow>
        <SettingRow label="Wide row" stack>
          <input aria-label="wide" />
        </SettingRow>
      </SettingGroup>,
    );
    const rows = container.querySelectorAll('[data-setting-row]');
    expect(rows[0]?.className).toContain('flex-row');
    expect(rows[0]?.className).not.toContain('flex-col');
    expect(rows[0]?.className).not.toMatch(/(^|\s)sm:/);
    expect(rows[1]?.className).toContain('flex-col');
    expect(container.querySelector('section')?.className).toContain('@container');
  });

  it('E2: the desktop two-pane block uses the same page width as every other screen', async () => {
    useDesktop();
    mockApi(ownerRoutes);
    const { container } = mount(owner, 'en', '/settings/reading');
    await screen.findByRole('heading', { name: 'Reading' });
    const grid = container.querySelector('[class*="grid-cols"]');
    expect(grid?.className).toContain('max-w-(--page-max)');
  });

  it('E3: a phone section page has the section title as h1, groups as h2', async () => {
    mockApi(ownerRoutes);
    const { container } = mount(owner, 'en', '/settings/reading');
    expect(await screen.findByRole('heading', { level: 1, name: 'Reading' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { level: 2, name: 'Reading languages' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { level: 3 })).not.toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it('E3: on desktop the section title is h2 under the h1 Settings and groups are h3', async () => {
    useDesktop();
    mockApi(ownerRoutes);
    mount(owner, 'en', '/settings/reading');
    expect(await screen.findByRole('heading', { level: 2, name: 'Reading' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'Settings' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { level: 3, name: 'Reading languages' })).toBeInTheDocument();
  });

  it('summaries use a comma, not a middle dot', async () => {
    mockApi(ownerRoutes);
    mount();
    const link = await screen.findByRole('link', { name: /^My profile/ });
    await vi.waitFor(() => expect(link.textContent).toMatch(/,/));
    for (const a of screen.getByRole('navigation', { name: 'Settings sections' }).querySelectorAll('a'))
      expect(a.textContent).not.toContain('·');
  });
});

describe('the way to the monitor (ARCHITECTURE §4.7)', () => {
  it('is listed for the owner', async () => {
    mockApi(ownerRoutes);
    mount(owner);
    expect(await screen.findByRole('link', { name: 'Monitoring' })).toHaveAttribute('href', '/monitor');
  });
  it('is not mentioned to anyone else', async () => {
    mockApi(ownerRoutes);
    mount(member);
    expect(await screen.findByRole('link', { name: 'Downloads' })).toBeInTheDocument();
    expect(screen.queryByText('Monitoring')).toBeNull();
  });
});

describe('the phone hub starts with the person', () => {
  it('shows their name as the way into My profile, before the groups', async () => {
    mockApi(ownerRoutes);
    mount();
    const link = await screen.findByRole('link', { name: /^My profile/ });
    expect(within(link).getByText(owner.name)).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'Settings sections' });
    expect(nav.querySelector('a')).toBe(link);
  });
});
