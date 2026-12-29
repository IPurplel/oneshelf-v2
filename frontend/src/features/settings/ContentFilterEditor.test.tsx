import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { keys } from '../../api/keys';
import { member, mockApi, owner, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { ContentFilterEditor } from './ContentFilterEditor';

const mount = (profile = member, language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<ContentFilterEditor profile={profile} open onClose={() => {}} />, {
    language,
    session: sessionFor(owner),
  });
const base = (filter = ['safe', 'suggestive']) => [
  { method: 'GET' as const, path: `/api/profiles/${member.id}/content-filter`, body: { mangadex: filter } },
  { method: 'GET' as const, path: '/api/sources', body: { items: sources } },
];

describe('ContentFilterEditor', () => {
  it('loads E41 and shows the four ratings, adult ones labelled', async () => {
    mockApi(base());
    mount();
    const dialog = await screen.findByRole('dialog');
    expect(await within(dialog).findByRole('checkbox', { name: 'Safe' })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: 'Suggestive' })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: /Erotica/ })).not.toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: /Erotica.*adult/ })).toBeInTheDocument();
    expect(within(dialog).getByRole('checkbox', { name: /Pornographic.*adult/ })).toBeInTheDocument();
  });

  it('cannot save with none checked', async () => {
    mockApi(base());
    mount();
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Safe' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Suggestive' }));
    expect(screen.getByText('Choose at least one rating.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save filter' })).toBeDisabled();
  });

  it('notes the unrated sources in one line that says how many, the names behind it', async () => {
    mockApi(base());
    mount();
    const note = await screen.findByText('3 sources have no content ratings');
    const box = note.closest('details') as HTMLDetailsElement;
    expect(box.open).toBe(false);
    expect(within(box).getAllByRole('listitem', { hidden: true })).toHaveLength(3);
  });

  it('saves with E42 and applies the §5.3 invalidations for another profile', async () => {
    const api = mockApi([
      ...base(),
      { method: 'PUT', path: `/api/profiles/${member.id}/content-filter`, handler: ({ body }) => ({ body }) },
    ]);
    const view = mount();
    const spy = vi.spyOn(view.queryClient, 'invalidateQueries');
    await userEvent.click(await screen.findByRole('checkbox', { name: /Erotica/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Save filter' }));
    await vi.waitFor(() => expect(api.calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(api.calls.find((c) => c.method === 'PUT')?.body).toEqual({
      mangadex: ['safe', 'suggestive', 'erotica'],
    });
    await vi.waitFor(() =>
      expect(view.queryClient.getQueryData(keys.contentFilter(member.id))).toEqual({
        mangadex: ['safe', 'suggestive', 'erotica'],
      }),
    );
    expect(spy).not.toHaveBeenCalledWith({ queryKey: keys.meSettings });
  });

  it("saving the owner's own filter also refreshes settings, search, shelf, continue and works", async () => {
    mockApi([
      { method: 'GET', path: `/api/profiles/${owner.id}/content-filter`, body: { mangadex: ['safe'] } },
      { method: 'GET', path: '/api/sources', body: { items: sources } },
      { method: 'PUT', path: `/api/profiles/${owner.id}/content-filter`, handler: ({ body }) => ({ body }) },
    ]);
    const view = renderWithProviders(<ContentFilterEditor profile={owner} open onClose={() => {}} />, {
      session: sessionFor(owner),
    });
    const spy = vi.spyOn(view.queryClient, 'invalidateQueries');
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Suggestive' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save filter' }));
    await vi.waitFor(() => expect(spy).toHaveBeenCalledWith({ queryKey: keys.meSettings }));
    for (const key of [['search'], keys.shelfAll, keys.continue, ['work']]) {
      expect(spy).toHaveBeenCalledWith({ queryKey: key });
    }
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    mockApi(base());
    mount(member, language);
    await screen.findAllByRole('checkbox');
    expect(await axeViolations(document.body)).toEqual([]);
  });
});
