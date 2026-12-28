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

/** Controls live behind a per-row disclosure: open the row of `name` first. */
const open = async (name: string) => {
  await userEvent.click(await screen.findByRole('button', { name: new RegExp(`^Settings for \\W*${name}`) }));
};

describe('Sources: summary and disclosure', () => {
  it('says how many sources work, out of all of them', async () => {
    mockApi(base([...sources, { ...webtoon, status: 'unavailable' }, tapas]));
    mount();
    const total = sources.length + 2;
    const working = sources.filter((s) => s.status === 'ok').length + 1;
    expect(await screen.findByText(`${working} of ${total} sources working`)).toBeInTheDocument();
  });

  it('starts collapsed: no control is rendered until a row is opened', async () => {
    mockApi(base());
    mount();
    const button = await screen.findByRole('button', { name: 'Settings for WEBTOON' });
    expect(button).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
    await userEvent.click(button);
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(document.getElementById(button.getAttribute('aria-controls') as string)).toBeVisible();
    expect(screen.getAllByRole('radio')).toHaveLength(2);
  });

  it('keeps one row open at a time and closes with a second press', async () => {
    mockApi(base());
    mount();
    await open('WEBTOON');
    await open('Tapas');
    expect(screen.getByRole('button', { name: 'Settings for WEBTOON' })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
    expect(screen.getAllByRole('radio')).toHaveLength(2); // only Tapas's
    await userEvent.click(screen.getByRole('button', { name: 'Settings for Tapas' }));
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  });

  it('shows the status in words on the collapsed row', async () => {
    mockApi(base());
    mount();
    const row = (await screen.findByRole('heading', { name: 'MangaDex' })).closest('li') as HTMLElement;
    expect(within(row).getByText('Working')).toBeInTheDocument();
  });

  it('shows the credit line only when it says something the name does not', async () => {
    mockApi(
      base([
        { ...webtoon, attribution: 'WEBTOON' },
        { ...tapas, attribution: 'Comics by their authors' },
      ]),
    );
    mount();
    const row = async (name: string) =>
      (await screen.findByRole('heading', { name })).closest('li') as HTMLElement;
    expect(within(await row('Tapas')).getByText('Comics by their authors')).toBeInTheDocument();
    expect(within(await row('WEBTOON')).getAllByText('WEBTOON')).toHaveLength(1);
  });

  it('opens with the keyboard', async () => {
    mockApi(base());
    mount();
    const button = await screen.findByRole('button', { name: 'Settings for WEBTOON' });
    button.focus();
    await userEvent.keyboard('{Enter}');
    expect(button).toHaveAttribute('aria-expanded', 'true');
  });

  it('a member gets no summary and no disclosure', async () => {
    mockApi(base());
    mount(member);
    await screen.findByText('WEBTOON');
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.queryByText(/sources working/)).not.toBeInTheDocument();
  });
});

describe('Sources: access level', () => {
  it('lists sources with the owner’s own hidden ones included (include_hidden=true)', async () => {
    const api = mockApi(base());
    mount();
    await open('WEBTOON');
    await screen.findByRole('group', { name: 'WEBTOON: how it opens' });
    expect(api.calls.find((c) => c.path === '/api/sources')?.url.searchParams.get('include_hidden')).toBe(
      'true',
    );
  });

  it('offers only the built levels, with one sentence each, and says why reading is not offered', async () => {
    mockApi(base());
    mount();
    await open('WEBTOON');
    const group = await screen.findByRole('group', { name: 'WEBTOON: how it opens' });
    expect(within(group).getByRole('radio', { name: /Link only/ })).not.toBeChecked();
    expect(within(group).getByRole('radio', { name: /Chapter list/ })).toBeChecked();
    expect(within(group).queryByRole('radio', { name: /Read in OneShelf/ })).not.toBeInTheDocument();
    expect(within(group).getAllByRole('radio')).toHaveLength(2);
    expect(within(group).getAllByText(/./, { selector: '[data-level-hint]' })).toHaveLength(2);
    expect(within(group).getByText(/terms restrict automated reading/)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^Settings for / }).length).toBe(list.length); // one row each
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
    await open('WEBTOON');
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
    await open('WEBTOON');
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
    await open('WEBTOON');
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
    await userEvent.click(
      await screen.findByRole('button', {
        name: language === 'en' ? /^Settings for \W*WEBTOON/ : /^إعدادات\s*\W*WEBTOON/,
      }),
    );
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
    await open('MangaDex');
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
    await open('نور بوك');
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
    await open('WEBTOON');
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

describe('Sources: ui-refresh review fixes', () => {
  it('the disclosure button sits in the same header as the name, in a bounded line (F5)', async () => {
    mockApi(base());
    mount();
    const button = await screen.findByRole('button', { name: 'Settings for WEBTOON' });
    const heading = screen.getByRole('heading', { name: 'WEBTOON' });
    const header = button.closest('[data-source-header]') as HTMLElement;
    expect(header).not.toBeNull();
    expect(header).toContainElement(heading);
    expect(header.className).toContain('relative');
    expect(header.firstElementChild?.className).toContain('max-w-');
  });

  it('writes the Arabic summary verb first with the right plural', async () => {
    mockApi(base([...sources.slice(0, 1), webtoon]));
    mount(owner, 'ar');
    expect(await screen.findByText('يعمل مصدران من 2')).toBeInTheDocument();
  });
});

describe('Sources: finding one among many', () => {
  const many: SourceInfo[] = Array.from({ length: 60 }, (_, i) => ({
    ...webtoon,
    id: `s${i}`,
    name: `Library ${i}`,
    access_levels: [],
    status: i === 41 ? 'unavailable' : i === 7 ? 'disabled' : 'ok',
  }));
  const names = () => screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);

  it('puts the ones that need attention first and the ones that are off last', async () => {
    mockApi(base(many));
    mount();
    await screen.findByText('Library 41');
    expect(names()[0]).toBe('Library 41');
    expect(names().at(-1)).toBe('Library 7');
  });

  it('filters by name and says when nothing matches', async () => {
    mockApi(base(many));
    mount();
    const field = await screen.findByRole('textbox', { name: 'Find a source' });
    await userEvent.type(field, 'library 33');
    expect(names()).toEqual(['Library 33']);
    await userEvent.type(field, 'zz');
    expect(screen.getByText('No source has that name.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(names()).toHaveLength(60);
  });

  it('can show only the ones that need attention', async () => {
    mockApi(base(many));
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Needs attention (1)' }));
    expect(names()).toEqual(['Library 41']);
    expect(screen.getByRole('button', { name: 'Off (1)' })).toHaveAttribute('aria-pressed', 'false');
  });

  it('has no search box for a handful of sources', async () => {
    mockApi(base());
    mount();
    await screen.findByText('WEBTOON');
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });
});
