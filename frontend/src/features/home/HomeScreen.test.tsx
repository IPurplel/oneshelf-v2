import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { continueItems, shelfItems } from '../shelf/testdata';
import { resetWarmed } from '../work/prefetch';
import HomeScreen from './HomeScreen';

beforeEach(resetWarmed);

const routes = (extra: object[] = []) => [
  { method: 'GET' as const, path: '/api/progress/continue', body: { items: continueItems } },
  { method: 'GET' as const, path: '/api/shelf', body: { items: shelfItems } },
  { method: 'GET' as const, path: /\/api\/reader\/units\/.+/, body: { unit: { id: 'x' } } },
  ...(extra as never[]),
];
const mount = (language: 'ar' | 'en' = 'en', profile = member) =>
  renderWithProviders(<HomeScreen />, {
    route: '/',
    path: '/',
    language,
    session: sessionFor(profile),
    routes: [{ path: '/search', element: <p>search reached</p> }],
  });

describe('HomeScreen', () => {
  it('opens on Continue reading; the title is the profile name, not a greeting', async () => {
    mockApi(routes());
    mount('en');
    expect(screen.getByRole('heading', { level: 1, name: 'Omar' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Continue reading' })).toBeInTheDocument();
    expect(screen.queryByText(/welcome/i)).not.toBeInTheDocument();
  });

  it('a card opens the reader at the saved unit; a finished chapter opens the next one', async () => {
    mockApi(routes());
    mount('en');
    const first = (await screen.findAllByRole('link', { name: /ون بيس/ }))[0] as HTMLElement;
    expect(first).toHaveAttribute('href', '/read/u-op-1089');
    expect(within(first).getByText(/Ch\. 1089/)).toBeInTheDocument();
    const second = screen.getAllByRole('link', { name: /Solo Leveling/ })[0] as HTMLElement;
    expect(second).toHaveAttribute('href', '/read/u-sl-180');
    expect(within(second).getByText('Up next')).toBeInTheDocument();
  });

  it('warms exactly one unit: the first card’s target', async () => {
    const api = mockApi(routes());
    mount('en');
    await screen.findAllByRole('link', { name: /ون بيس/ });
    await vi.waitFor(() =>
      expect(api.calls.filter((c) => c.path.startsWith('/api/reader/units/'))).toHaveLength(1),
    );
    expect(api.calls.find((c) => c.path.startsWith('/api/reader/units/'))?.path).toBe(
      '/api/reader/units/u-op-1089',
    );
  });

  it('lists the shelf’s twelve most recent works, then Open shelf', async () => {
    const api = mockApi(routes());
    mount('en');
    expect(await screen.findByRole('heading', { name: 'Recently on your shelf' })).toBeInTheDocument();
    const call = api.calls.find((c) => c.path === '/api/shelf');
    expect(call?.url.searchParams.get('sort')).toBe('recent');
    expect(await screen.findByRole('link', { name: /Vagabond/ })).toHaveAttribute('href', '/works/w-vg');
    expect(screen.getByRole('link', { name: 'Open shelf' })).toHaveAttribute('href', '/shelf');
  });

  it('shows the empty state with a Search action', async () => {
    mockApi([
      { method: 'GET', path: '/api/progress/continue', body: { items: [] } },
      { method: 'GET', path: '/api/shelf', body: { items: [] } },
    ]);
    mount('en');
    expect(
      await screen.findByText('Nothing in progress yet. Find a work and open its first chapter.'),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Search' }));
    expect(await screen.findByText('search reached')).toBeInTheDocument();
  });

  it('shows an error with retry, in Arabic', async () => {
    mockApi([
      { method: 'GET', path: '/api/progress/continue', status: 500, body: problem('INTERNAL', 500) },
      { method: 'GET', path: '/api/shelf', body: { items: [] } },
    ]);
    mount('ar', owner);
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'أعد المحاولة' })).toBeInTheDocument();
  });

  it.each(['ar', 'en'] as const)('renders and passes axe (%s)', async (language) => {
    mockApi(routes());
    const { container } = mount(language, language === 'ar' ? owner : member);
    await screen.findAllByRole('link', { name: /ون بيس/ });
    expect(await axeViolations(container)).toEqual([]);
  });
});
