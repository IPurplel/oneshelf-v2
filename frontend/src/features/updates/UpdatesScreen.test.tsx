import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, problem, renderWithProviders, sessionFor } from '../../test';
import { axeViolations } from '../../test/axe';
import { NOW, older, page, solo, vagabond } from './testdata';
import UpdatesScreen from './UpdatesScreen';

const mount = (language: 'ar' | 'en' = 'en') =>
  renderWithProviders(<UpdatesScreen />, {
    route: '/updates',
    path: '/updates',
    language,
    session: sessionFor(language === 'ar' ? owner : member),
    routes: [
      { path: '/works/:id', element: <p>work reached</p> },
      { path: '/following', element: <p>following reached</p> },
    ],
  });
const list = (body: unknown, status = 200) => ({
  method: 'GET' as const,
  path: '/api/notifications',
  body,
  status,
});

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date(NOW) });
});
afterEach(() => {
  vi.useRealTimers();
});

describe('UpdatesScreen', () => {
  it('renders rows with plural text, chapter numbers, and day groups', async () => {
    mockApi([list(page([vagabond, solo, older]))]);
    mount();
    expect(await screen.findByRole('heading', { name: 'Today' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Yesterday' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /^Dec 10, 2026$/ })).toBeInTheDocument();
    const row = screen.getByRole('link', { name: /Vagabond/ });
    expect(within(row).getByText('3 new chapters')).toBeInTheDocument();
    expect(within(row).getByText('326 to 328')).toBeInTheDocument();
    expect(
      within(screen.getByRole('link', { name: /أرض الأحلام/ })).getByText('1 new chapter'),
    ).toBeInTheDocument();
    // more units than shown: the list is cut with an ellipsis
    expect(
      within(screen.getByRole('link', { name: /Frieren/ })).getByText('8 new chapters'),
    ).toBeInTheDocument();
    expect(screen.getByText('100, 101, 102, …')).toBeInTheDocument();
  });

  it('marks unread rows with text, not only colour', async () => {
    mockApi([list(page([vagabond, solo]))]);
    mount();
    const unread = await screen.findByRole('link', { name: /Vagabond/ });
    expect(within(unread).getByText('Unread')).toBeInTheDocument();
    expect(within(screen.getByRole('link', { name: /أرض الأحلام/ })).queryByText('Unread')).toBeNull();
  });

  it('mark all posts {all: true} and the unread marks disappear', async () => {
    let unread = true;
    const api = mockApi([
      {
        method: 'GET',
        path: '/api/notifications',
        handler: () => ({ body: page([{ ...vagabond, read: !unread }, solo], unread ? 1 : 0) }),
      },
      {
        method: 'POST',
        path: '/api/notifications/read',
        handler: () => {
          unread = false;
          return { body: { updated: 1, unread: 0 } };
        },
      },
    ]);
    mount();
    await screen.findByText('Unread');
    await userEvent.click(screen.getByRole('button', { name: 'Mark all as read' }));
    await vi.waitFor(() => expect(screen.queryByText('Unread')).toBeNull());
    const post = api.calls.find((c) => c.method === 'POST');
    expect(post?.body).toEqual({ all: true });
    expect(screen.queryByRole('button', { name: 'Mark all as read' })).toBeNull();
  });

  it('hides mark all when nothing is unread', async () => {
    mockApi([list(page([solo]))]);
    mount();
    await screen.findByRole('link', { name: /أرض الأحلام/ });
    expect(screen.queryByRole('button', { name: 'Mark all as read' })).toBeNull();
  });

  it('More requests the next page with before=', async () => {
    const api = mockApi([
      {
        method: 'GET',
        path: '/api/notifications',
        handler: ({ url }) =>
          url.searchParams.get('before') === 'cursor-1'
            ? { body: page([older], 0, null) }
            : { body: page([vagabond], 1, 'cursor-1') },
      },
    ]);
    mount();
    await screen.findByRole('link', { name: /Vagabond/ });
    await userEvent.click(screen.getByRole('button', { name: 'More' }));
    await screen.findByRole('link', { name: /Frieren/ });
    expect(api.calls.some((c) => c.url.searchParams.get('before') === 'cursor-1')).toBe(true);
    expect(screen.getByRole('link', { name: /Vagabond/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'More' })).toBeNull();
  });

  it('empty state', async () => {
    mockApi([list(page([]))]);
    mount();
    expect(
      await screen.findByText('No updates yet. Follow a work to hear about its new chapters.'),
    ).toBeInTheDocument();
    // a work to follow is found in Search; what is followed already stays one tap away in the title line
    expect(screen.getByRole('link', { name: 'Search' })).toHaveAttribute('href', '/search');
    expect(screen.getByRole('link', { name: 'Following' })).toHaveAttribute('href', '/following');
  });

  it('error state retries', async () => {
    mockApi([list(problem('INTERNAL', 500), 500)]);
    mount();
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });

  it('tapping a row opens the work page', async () => {
    mockApi([list(page([vagabond]))]);
    mount();
    const row = await screen.findByRole('link', { name: /Vagabond/ });
    expect(row).toHaveAttribute('href', '/works/w-vg');
    await userEvent.click(row);
    expect(await screen.findByText('work reached')).toBeInTheDocument();
  });

  it('the header links to Following', async () => {
    mockApi([list(page([solo]))]);
    mount();
    await userEvent.click(await screen.findByRole('link', { name: 'Following' }));
    expect(await screen.findByText('following reached')).toBeInTheDocument();
  });

  it('Arabic row: RTL plural, Western digits, isolated numbers', async () => {
    mockApi([list(page([vagabond, older]))]);
    mount('ar');
    const row = await screen.findByRole('link', { name: /Vagabond/ });
    expect(within(row).getByText('3 فصول جديدة')).toBeInTheDocument();
    expect(within(row).getByText('326 إلى 328').tagName).toBe('BDI');
    expect(within(row).getByText('غير مقروء')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'اليوم' })).toBeInTheDocument();
    expect(
      within(screen.getByRole('link', { name: /Frieren/ })).getByText('8 فصول جديدة'),
    ).toBeInTheDocument();
    expect(row).toMatchSnapshot();
  });

  it('Arabic: one new chapter names its number alone', async () => {
    mockApi([list(page([solo]))]);
    mount('ar');
    const row = await screen.findByRole('link', { name: /أرض الأحلام/ });
    expect(within(row).getByText('45').tagName).toBe('BDI');
  });

  it('Read opens the first new chapter and marks that row read', async () => {
    const api = mockApi([
      list(page([vagabond])),
      { method: 'POST', path: '/api/notifications/read', body: { updated: 1, unread: 0 } },
    ]);
    mount();
    const read = await screen.findByRole('link', { name: 'Read ch. 326' });
    expect(read).toHaveAttribute('href', '/read/u-1');
    expect(read).toHaveAccessibleDescription(/Vagabond/);
    await userEvent.click(read);
    await vi.waitFor(() =>
      expect(api.calls.find((c) => c.method === 'POST')?.body).toEqual({ ids: ['n-3'] }),
    );
  });

  it('has no axe violations', async () => {
    mockApi([list(page([vagabond, solo]))]);
    const { container } = mount();
    await screen.findByRole('link', { name: /Vagabond/ });
    expect(await axeViolations(container)).toEqual([]);
  });
});
