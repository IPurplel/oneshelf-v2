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
