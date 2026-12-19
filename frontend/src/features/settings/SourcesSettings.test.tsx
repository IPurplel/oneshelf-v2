import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { sources } from '../shelf/testdata';
import { accessChangedKey } from '../work/hooks';
import { SourcesSection } from './SourcesSection';
import { tapas, webtoon } from './settings.fixtures';

const list = [...sources, webtoon, tapas];
const base = (items = list) => [{ method: 'GET' as const, path: '/api/sources', body: { items } }];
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
