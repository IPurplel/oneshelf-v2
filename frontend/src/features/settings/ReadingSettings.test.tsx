import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { ReadingSettings } from './ReadingSettings';
import { settingsBody } from './settings.fixtures';

const routes = (next: 0 | 1 | 2 | 3 = 0) => [
  {
    method: 'GET' as const,
    path: '/api/me/settings',
    body: settingsBody({ auto_download: { next_units: next } }),
  },
  { method: 'GET' as const, path: '/api/profiles', body: { items: [owner, member] } },
  { method: 'GET' as const, path: '/api/sources', body: { items: sources } },
];
const mount = (profile = member, language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<ReadingSettings isOwner={profile.is_owner} />, {
    language,
    session: sessionFor(profile),
  });

describe('ReadingSettings: auto-download', () => {
  it('shows the saved choice, off by default', async () => {
    mockApi(routes());
    mount();
    const group = await screen.findByRole('radiogroup', { name: 'Download the next chapters automatically' });
    expect(within(group).getByRole('radio', { name: 'Off' })).toBeChecked();
    expect(
      within(group)
        .getAllByRole('radio')
        .map((r) => r.textContent),
    ).toEqual(['Off', '1 chapter', '2 chapters', '3 chapters']);
  });

  it('auto-download segmented PATCHes me/settings', async () => {
    const api = mockApi([
      ...routes(),
      {
        method: 'PATCH',
        path: '/api/me/settings',
        handler: ({ body }) => ({
          body: settingsBody({ auto_download: (body as { auto_download: { next_units: 2 } }).auto_download }),
        }),
      },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('radio', { name: '2 chapters' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ auto_download: { next_units: 2 } });
    await vi.waitFor(() => expect(screen.getByRole('radio', { name: '2 chapters' })).toBeChecked());
  });

  it('is there for the owner too', async () => {
    mockApi(routes(3));
    mount(owner);
    expect(await screen.findByRole('radio', { name: '3 chapters' })).toBeChecked();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(routes());
    const { container } = mount(member, language);
    await screen.findAllByRole('radio');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('ReadingSettings: languages', () => {
  const patchRoute = {
    method: 'PATCH' as const,
    path: '/api/me/settings',
    handler: ({ body }: { body: unknown }) => ({
      body: settingsBody({ content_languages: (body as { content_languages: string[] }).content_languages }),
    }),
  };

  it('keeps the chosen and common languages in sight, the others behind one line that says how many', async () => {
    mockApi(routes());
    mount();
    const french = await screen.findByRole('button', { name: 'French' });
    expect(french.closest('details')).toBeNull();
    const more = screen.getByText(/^More languages \(\d+\)$/).closest('details') as HTMLDetailsElement;
    expect(more.open).toBe(false);
    expect(screen.getByRole('button', { name: 'Urdu', hidden: true }).closest('details')).toBe(more);
  });

  it('shows toggle chips with the saved languages pressed and names the primary one', async () => {
    mockApi(routes());
    mount();
    const arabic = await screen.findByRole('button', { name: 'Arabic' });
    expect(arabic).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'French' })).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByText('Primary language: Arabic')).toBeInTheDocument();
  });

  it('every language offered can be chosen, also with ten chosen already', async () => {
    const ten = ['ar', 'en', 'fr', 'es', 'pt-br', 'de', 'ru', 'tr', 'id', 'ja'];
    const api = mockApi([
      { method: 'GET', path: '/api/me/settings', body: settingsBody({ content_languages: ten }) },
      ...routes(),
      patchRoute,
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Urdu' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({ content_languages: [...ten, 'ur'] });
    expect(screen.getByRole('button', { name: 'Polish' })).toBeInTheDocument();
  });

  it('appends a newly chosen language after the existing ones', async () => {
    const api = mockApi([...routes(), patchRoute]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'French' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PATCH')?.body).toEqual({
      content_languages: ['ar', 'en', 'fr'],
    });
  });

  it('two languages tapped one right after the other are both kept', async () => {
    let release = () => {};
    const wait = new Promise<void>((resolve) => {
      release = resolve;
    });
    const api = mockApi([...routes(), { ...patchRoute, wait }]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'French' }));
    expect(screen.getByRole('button', { name: 'French' })).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(screen.getByRole('button', { name: 'Spanish' }));
    release();
    await vi.waitFor(() => expect(api.calls.filter((c) => c.method === 'PATCH')).toHaveLength(2));
    expect(api.calls.filter((c) => c.method === 'PATCH')[1]?.body).toEqual({
      content_languages: ['ar', 'en', 'fr', 'es'],
    });
  });

  it('removing the primary language promotes the next one', async () => {
    mockApi([...routes(), patchRoute]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Arabic' }));
    expect(await screen.findByText('Primary language: English')).toBeInTheDocument();
  });

  it('never lets the last language be removed', async () => {
    const api = mockApi([
      { method: 'GET', path: '/api/me/settings', body: settingsBody({ content_languages: ['ar'] }) },
      { method: 'GET', path: '/api/profiles', body: { items: [owner, member] } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      patchRoute,
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'Arabic' }));
    expect(api.calls.some((c) => c.method === 'PATCH')).toBe(false);
  });
});

describe('ReadingSettings: content settings', () => {
  it('tells a member who sets the filter and what is allowed', async () => {
    mockApi(routes());
    mount();
    expect(await screen.findByText(/sets the content settings for this profile/)).toBeInTheDocument();
    expect(screen.getByText('MangaDex ratings shown')).toBeInTheDocument();
  });

  it('tells the owner where the filter is set', async () => {
    mockApi(routes());
    mount(owner);
    expect(await screen.findByText(/You set the content settings/)).toBeInTheDocument();
  });

  it('no longer carries the downloads and following links (the hub does)', async () => {
    mockApi(routes());
    mount();
    await screen.findAllByRole('radio');
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });
});

describe('ReadingSettings: ui-refresh review fixes', () => {
  it('names the auto-download row once: the Segmented label is visually hidden (F3)', async () => {
    mockApi(routes());
    mount();
    const group = await screen.findByRole('radiogroup', { name: 'Download the next chapters automatically' });
    expect(
      within(group.parentElement as HTMLElement).getByText('Download the next chapters automatically'),
    ).toHaveClass('sr-only');
  });

  it('labels the filter row with the ratings as its description (F3)', async () => {
    mockApi(routes());
    mount();
    expect(await screen.findByText('MangaDex ratings shown')).toBeInTheDocument();
    expect(screen.queryByText(/^Shown from MangaDex/)).not.toBeInTheDocument();
  });

  it('the only chosen language is marked aria-disabled; others stay enabled (F7)', async () => {
    mockApi([
      { method: 'GET', path: '/api/me/settings', body: settingsBody({ content_languages: ['ar'] }) },
      { method: 'GET', path: '/api/profiles', body: { items: [owner, member] } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
    ]);
    mount();
    expect(await screen.findByRole('button', { name: 'Arabic' })).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByRole('button', { name: 'English' })).not.toHaveAttribute('aria-disabled');
  });

  it('tapping the only language keeps it and says so in a polite live region (F7)', async () => {
    mockApi([
      { method: 'GET', path: '/api/me/settings', body: settingsBody({ content_languages: ['ar'] }) },
      { method: 'GET', path: '/api/profiles', body: { items: [owner, member] } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
    ]);
    mount();
    const arabic = await screen.findByRole('button', { name: 'Arabic' });
    const live = document.querySelector('p[aria-live="polite"]') as HTMLElement;
    expect(live).toBeEmptyDOMElement();
    await userEvent.click(arabic);
    expect(live).toHaveTextContent('Keep at least one language');
  });

  it('says it in Arabic', async () => {
    mockApi([
      { method: 'GET', path: '/api/me/settings', body: settingsBody({ content_languages: ['ar'] }) },
      { method: 'GET', path: '/api/profiles', body: { items: [owner, member] } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
    ]);
    mount(member, 'ar');
    const chip = await screen.findByRole('button', { name: 'العربية' });
    await userEvent.click(chip);
    expect(document.querySelector('p[aria-live="polite"]')).toHaveTextContent('اختر لغة واحدة على الأقل');
  });
});
