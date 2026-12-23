import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { ProfilesSection } from './ProfilesSection';

const routes = [
  { method: 'GET' as const, path: '/api/people', body: { items: [owner, member] } },
  { method: 'GET' as const, path: '/api/session', body: sessionFor(owner) },
  { method: 'GET' as const, path: '/api/sources', body: { items: sources } },
  { method: 'GET' as const, path: `/api/profiles/${member.id}/content-filter`, body: { mangadex: ['safe'] } },
  { method: 'GET' as const, path: `/api/profiles/${member.id}/hidden-sources`, body: { source_ids: [] } },
];
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<ProfilesSection />, { language, session: sessionFor(owner) });

async function choose(profileName: string, item: string) {
  await userEvent.click(await screen.findByRole('button', { name: `Actions for ${profileName}` }));
  await userEvent.click(screen.getByRole('menuitem', { name: item }));
}

describe('ProfilesSection', () => {
  it('one row per profile; the owner line, no delete for the owner', async () => {
    mockApi(routes);
    mount();
    const rows = await screen.findAllByRole('listitem');
    expect(rows).toHaveLength(2);
    expect(within(rows[0] as HTMLElement).getByText('Server owner, protected by a PIN')).toBeInTheDocument();
    await userEvent.click(within(rows[0] as HTMLElement).getByRole('button', { name: /Actions for/ }));
    expect(screen.queryByRole('menuitem', { name: 'Delete profile' })).not.toBeInTheDocument();
    expect(screen.getByRole('menuitem', { name: 'Content settings' })).toBeInTheDocument();
  });

  it('menu → Edit profile opens the form in a sheet and saves', async () => {
    const api = mockApi([
      ...routes,
      { method: 'PATCH', path: `/api/profiles/${member.id}`, handler: ({ body }) => ({ body }) },
    ]);
    mount();
    await choose(member.name, 'Edit profile');
    const sheet = await screen.findByRole('dialog');
    const name = within(sheet).getByLabelText('Name');
    await userEvent.clear(name);
    await userEvent.type(name, 'Omar B');
    await userEvent.click(within(sheet).getByRole('button', { name: 'Save changes' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PATCH')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({ name: 'Omar B' });
  });

  it('menu → Content settings opens the content filter', async () => {
    mockApi(routes);
    mount();
    await choose(member.name, 'Content settings');
    const sheet = await screen.findByRole('dialog');
    expect(await within(sheet).findByRole('checkbox', { name: 'Safe' })).toBeChecked();
  });

  it('menu → Hidden sources opens the picker', async () => {
    mockApi(routes);
    mount();
    await choose(member.name, 'Hidden sources');
    const sheet = await screen.findByRole('dialog', { name: `Sources for ${member.name}` });
    expect(await within(sheet).findAllByRole('checkbox')).toHaveLength(sources.length);
  });

  it('menu → Delete profile asks first, then deletes', async () => {
    const api = mockApi([...routes, { method: 'DELETE', path: `/api/profiles/${member.id}`, status: 204 }]);
    mount();
    await choose(member.name, 'Delete profile');
    const dialog = await screen.findByRole('dialog');
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete profile' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true));
  });

  it('New profile opens the create form in a sheet', async () => {
    const api = mockApi([
      ...routes,
      { method: 'POST', path: '/api/profiles', status: 201, body: { ...member, id: 'p-new', name: 'Lina' } },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New profile' }));
    const sheet = await screen.findByRole('dialog');
    await userEvent.type(within(sheet).getByLabelText('Name'), 'Lina');
    await userEvent.click(within(sheet).getByRole('button', { name: 'Create profile' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'POST')).toBe(true));
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(routes);
    const { container } = mount(language);
    await screen.findAllByRole('listitem');
    expect(await axeViolations(container)).toEqual([]);
  });

  it('an old error is gone when the form is opened again', async () => {
    mockApi([
      ...routes,
      { method: 'POST', path: '/api/profiles', status: 409, body: problem('NAME_TAKEN', 409) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('button', { name: 'New profile' }));
    let dialog = await screen.findByRole('dialog');
    await userEvent.type(within(dialog).getByLabelText('Name'), 'Sara');
    await userEvent.click(within(dialog).getByRole('button', { name: /Create/ }));
    expect(await within(dialog).findByRole('alert')).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await userEvent.click(screen.getByRole('button', { name: 'New profile' }));
    dialog = await screen.findByRole('dialog');
    expect(within(dialog).queryByRole('alert')).toBeNull();
  });
});

describe('ProfilesSection and the session', () => {
  it('editing your own profile reads the session again', async () => {
    const api = mockApi([
      ...routes,
      { method: 'PATCH', path: `/api/profiles/${owner.id}`, handler: () => ({ body: owner }) },
    ]);
    mount();
    const rows = await screen.findAllByRole('listitem');
    await userEvent.click(within(rows[0] as HTMLElement).getByRole('button', { name: /Actions for/ }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Edit profile' }));
    const sheet = await screen.findByRole('dialog');
    await userEvent.click(within(sheet).getByRole('button', { name: 'Save changes' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.path === '/api/session')).toBe(true));
  });
});
