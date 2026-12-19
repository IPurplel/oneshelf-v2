import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { keys } from '../../api/keys';
import { member, mockApi, owner, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { HiddenSourcesEditor } from './HiddenSourcesEditor';
import { tapas, webtoon } from './settings.fixtures';

const list = [...sources, webtoon, tapas];
const base = (hidden: string[] = []) => [
  { method: 'GET' as const, path: '/api/sources', body: { items: list } },
  { method: 'GET' as const, path: `/api/profiles/${member.id}/hidden-sources`, body: { source_ids: hidden } },
];
const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<HiddenSourcesEditor profile={member} open onClose={() => {}} />, {
    language,
    session: sessionFor(owner),
  });

describe('HiddenSourcesEditor (E45)', () => {
  it('loads the profile’s hidden sources; hidden ones are unchecked ("shown") so they can be shown again', async () => {
    const api = mockApi(base(['tapas']));
    mount();
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByRole('checkbox', { name: 'WEBTOON' })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: 'Tapas' })).not.toBeChecked();
    expect(within(dialog).getAllByRole('checkbox')).toHaveLength(list.length);
    // the list comes from the owner's include_hidden=true view
    expect(api.calls.find((c) => c.path === '/api/sources')?.url.searchParams.get('include_hidden')).toBe(
      'true',
    );
  });

  it('owner hides a source for a profile and E45 is called', async () => {
    const api = mockApi([
      ...base(),
      { method: 'PUT', path: `/api/profiles/${member.id}/hidden-sources`, handler: ({ body }) => ({ body }) },
    ]);
    const view = mount();
    await userEvent.click(await screen.findByRole('checkbox', { name: 'WEBTOON' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ source_ids: ['webtoon'] });
    await vi.waitFor(() =>
      expect(view.queryClient.getQueryData(keys.hiddenSources(member.id))).toEqual({
        source_ids: ['webtoon'],
      }),
    );
  });

  it('keeps hidden ids in the order given and un-hides by unchecking nothing else', async () => {
    const api = mockApi([
      ...base(['tapas', 'webtoon']),
      { method: 'PUT', path: `/api/profiles/${member.id}/hidden-sources`, handler: ({ body }) => ({ body }) },
    ]);
    mount();
    await userEvent.click(await screen.findByRole('checkbox', { name: 'WEBTOON' })); // show it again
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({ source_ids: ['tapas'] });
  });

  it("changing the owner's own list also refreshes sources, search, shelf, continue and works", async () => {
    mockApi([
      { method: 'GET', path: '/api/sources', body: { items: list } },
      { method: 'GET', path: `/api/profiles/${owner.id}/hidden-sources`, body: { source_ids: [] } },
      { method: 'PUT', path: `/api/profiles/${owner.id}/hidden-sources`, handler: ({ body }) => ({ body }) },
    ]);
    const view = renderWithProviders(<HiddenSourcesEditor profile={owner} open onClose={() => {}} />, {
      session: sessionFor(owner),
    });
    const spy = vi.spyOn(view.queryClient, 'invalidateQueries');
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Tapas' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    for (const key of [keys.sources, ['search'], keys.shelfAll, keys.continue, ['work']]) {
      await vi.waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: key }));
    }
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(base(['tapas']));
    mount(language);
    await screen.findAllByRole('checkbox');
    expect(await axeViolations(document.body)).toEqual([]);
  });
});
