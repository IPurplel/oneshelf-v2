import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { SourceInfo } from '../../api/types';
import { member, mockApi, owner, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { accessChangedKey } from '../work/hooks';
import { filesSettings } from './files.fixtures';
import { SourcesSection } from './SourcesSection';
import { tapas, webtoon } from './settings.fixtures';

const list = [...sources, webtoon, tapas];
const base = (items = list) => [
  { method: 'GET' as const, path: '/api/sources', body: { items } },
  { method: 'GET' as const, path: '/api/settings/files', body: filesSettings() },
];
const mount = (profile = owner, language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<SourcesSection readOnly={!profile.is_owner} />, {
    language,
    session: sessionFor(profile),
  });

describe('Sources: access level', () => {
  it('lists sources with the owner’s own hidden ones included (include_hidden=true)', async () => {
    const api = mockApi(base());
    mount();
    await screen.findByRole('group', { name: 'WEBTOON: how it opens' });
    expect(api.calls.find((c) => c.path === '/api/sources')?.url.searchParams.get('include_hidden')).toBe(
      'true',
    );
  });

  it('offers only the built levels, with one sentence each, and says why reading is not offered', async () => {
    mockApi(base());
    mount();
    const group = await screen.findByRole('group', { name: 'WEBTOON: how it opens' });
    expect(within(group).getByRole('radio', { name: /Link only/ })).not.toBeChecked();
    expect(within(group).getByRole('radio', { name: /Chapter list/ })).toBeChecked();
    expect(within(group).queryByRole('radio', { name: /Read in OneShelf/ })).not.toBeInTheDocument();
    expect(within(group).getAllByRole('radio')).toHaveLength(2);
    expect(within(group).getAllByText(/./, { selector: '[data-level-hint]' })).toHaveLength(2);
    expect(within(group).getByText(/terms restrict automated reading/)).toBeInTheDocument();
    expect(screen.getAllByRole('group', { name: /how it opens/ })).toHaveLength(2); // WEBTOON and Tapas only
  });

  it('owner changes WEBTOON access and E19 is called with settings.access', async () => {
    const api = mockApi([
      ...base(),
      {
        method: 'PATCH',
        path: '/api/sources/webtoon',
        handler: ({ body }) => ({
          body: { ...webtoon, ...(body as object), settings: (body as { settings: object }).settings },
        }),
      },
    ]);
    mount();
    const group = await screen.findByRole('group', { name: 'WEBTOON: how it opens' });
    await userEvent.click(within(group).getByRole('radio', { name: /Link only/ }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PATCH')).toBe(true));
    const patch = api.calls.find((c) => c.method === 'PATCH');
    expect(patch?.path).toBe('/api/sources/webtoon');
    expect(patch?.body).toEqual({ settings: { access: 'link' } });
  });

  it('after the change, open work pages wait for the refresh before showing the new availability', async () => {
    mockApi([
      ...base(),
      { method: 'PATCH', path: '/api/sources/webtoon', body: { ...webtoon, settings: { access: 'link' } } },
    ]);
    const view = mount();
    const spy = vi.spyOn(view.queryClient, 'invalidateQueries');
    const group = await screen.findByRole('group', { name: 'WEBTOON: how it opens' });
    await userEvent.click(within(group).getByRole('radio', { name: /Link only/ }));
    await vi.waitFor(() =>
      expect(view.queryClient.getQueryData(accessChangedKey('webtoon'))).toEqual(expect.any(Number)),
    );
    expect(spy).toHaveBeenCalledWith({ queryKey: ['track'] });
    expect(spy).toHaveBeenCalledWith({ queryKey: ['search'] });
  });

  it('a stored `read` shows as the chapter list while reading is not built', async () => {
    mockApi(base([...sources, { ...webtoon, settings: { access: 'read' } }, tapas]));
    mount();
    const group = await screen.findByRole('group', { name: 'WEBTOON: how it opens' });
    expect(within(group).getByRole('radio', { name: /Link only/ })).not.toBeChecked();
    expect(within(group).getByRole('radio', { name: /Chapter list/ })).toBeChecked();
  });

  it('a member sees the level read-only, as words, with no controls', async () => {
    mockApi(base());
    mount(member);
    expect(await screen.findByText('WEBTOON')).toBeInTheDocument();
    expect(screen.getByText('Chapter list')).toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    expect(screen.queryByText('MangaDex')).not.toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(base());
    const { container } = mount(owner, language);
    await screen.findAllByRole('radio');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('Sources: download policy (O-16)', () => {
  const withPolicy = [
    ...sources.map((s) => (s.id === 'mangadex' ? { ...s, downloads: 'allowed' as const } : s)),
    webtoon,
  ];

  it('owner toggles Allow downloads and E55 is PUT with the whole object', async () => {
    const api = mockApi([
      ...base(withPolicy),
      { method: 'PUT', path: '/api/settings/files', handler: ({ body }) => ({ body }) },
    ]);
    mount();
    const row = (await screen.findByRole('heading', { name: 'MangaDex' })).closest('li') as HTMLElement;
    const toggle = await within(row).findByRole('switch', { name: 'MangaDex: Allow downloads' });
    expect(toggle).toBeChecked();
    await userEvent.click(toggle);
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual(
      filesSettings({ source_downloads: { mangadex: false, noorbook: false } }),
    );
  });

  it('a source that is off shows the switch off, and turning it on sends true', async () => {
    const api = mockApi([
      ...base(withPolicy),
      { method: 'PUT', path: '/api/settings/files', handler: ({ body }) => ({ body }) },
    ]);
    mount();
    const row = (await screen.findByText('نور بوك')).closest('li') as HTMLElement;
    const toggle = await within(row).findByRole('switch', { name: 'نور بوك: Allow downloads' });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toMatchObject({
      source_downloads: { mangadex: true, noorbook: true },
    });
  });

  it('a never source has no switch and says why', async () => {
    mockApi(base(withPolicy));
    mount();
    const row = (await screen.findByRole('heading', { name: 'WEBTOON' })).closest('li') as HTMLElement;
    expect(within(row).queryByRole('switch', { name: /Allow downloads/ })).not.toBeInTheDocument();
    expect(within(row).getByText(/Downloads are never available for this source/)).toBeInTheDocument();
  });

  it('a member sees no download controls and sends no E55 request', async () => {
    const api = mockApi(base(withPolicy));
    mount(member);
    await screen.findByText('WEBTOON');
    expect(screen.queryByText(/Allow downloads/)).not.toBeInTheDocument();
    expect(api.calls.some((c) => c.path === '/api/settings/files')).toBe(false);
  });
});

describe('Sources: the local source', () => {
  const local: SourceInfo = {
    ...webtoon,
    id: 'local',
    name: 'ملفاتي · My files',
    attribution: 'Imported files',
    access_levels: [],
    downloads: 'off',
  };
  it('reads ملفاتي only in Arabic, and My files only in English', async () => {
    mockApi(base([local]));
    const ar = mount(owner, 'ar');
    expect(await screen.findByRole('heading', { name: 'ملفاتي' })).toBeInTheDocument();
    expect(screen.queryByText(/My files|Imported files/)).not.toBeInTheDocument();
    ar.unmount();
    mockApi(base([local]));
    mount(owner, 'en');
    expect(await screen.findByRole('heading', { name: 'My files' })).toBeInTheDocument();
    expect(screen.queryByText(/ملفاتي/)).not.toBeInTheDocument();
  });
});
