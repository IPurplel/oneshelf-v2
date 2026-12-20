import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { member, mockApi, owner, renderWithProviders, sessionFor } from '../test';
import { axeViolations } from '../test/axe';
import Shell from './Shell';

const mount = (profile = owner, language: 'ar' | 'en' = 'ar') =>
  renderWithProviders(<Shell />, {
    route: '/shelf',
    path: '/',
    language,
    session: sessionFor(profile),
    routes: [
      { path: '/shelf', element: <Shell />, children: [{ index: true, element: <h1>shelf page</h1> }] },
      { path: '/profiles', element: <p>picker reached</p> },
    ],
  });

const summary = (unread: number) => ({
  method: 'GET' as const,
  path: '/api/follows/summary',
  body: { unread, works: [] },
});

describe('Shell updates destination', () => {
  it('shows the unread count from E67 and puts it in the accessible name', async () => {
    mockApi([summary(3)]);
    mount(member, 'en');
    const links = await screen.findAllByRole('link', { name: 'Updates, 3 unread' });
    expect(links.length).toBe(2);
    for (const link of links) expect(link).toHaveAttribute('href', '/updates');
    expect(screen.getAllByText('3').length).toBeGreaterThan(0);
  });

  it('hides the badge at 0', async () => {
    const api = mockApi([summary(0)]);
    mount(member, 'en');
    await vi.waitFor(() => expect(api.calls.some((c) => c.path === '/api/follows/summary')).toBe(true));
    expect(screen.getAllByRole('link', { name: 'Updates' }).length).toBe(2);
    expect(screen.queryByText('0')).toBeNull();
  });

  it('caps the visible count at 99+ but keeps the real count in the name', async () => {
    mockApi([summary(120)]);
    mount(member, 'en');
    expect((await screen.findAllByText('99+')).length).toBe(2);
    expect(screen.getAllByRole('link', { name: 'Updates, 120 unread' }).length).toBe(2);
  });

  it('is RTL with an Arabic plural name', async () => {
    mockApi([summary(3)]);
    mount(member, 'ar');
    expect((await screen.findAllByRole('link', { name: 'التحديثات، 3 تحديثات غير مقروءة' })).length).toBe(2);
    expect(document.documentElement.dir).toBe('rtl');
  });

  it('the 99+ count is LTR in an Arabic UI', async () => {
    mockApi([summary(137)]);
    mount(member, 'ar');
    const chips = await screen.findAllByText('99+');
    expect(chips.length).toBe(2);
    for (const chip of chips) expect(chip).toHaveAttribute('dir', 'ltr');
  });

  it('the Arabic accessible name says تحديثات', async () => {
    mockApi([summary(1)]);
    mount(member, 'ar');
    expect((await screen.findAllByRole('link', { name: 'التحديثات، تحديث واحد غير مقروء' })).length).toBe(2);
  });

  it('opens the event stream once for the profile and closes it on unmount', () => {
    const instances: { closed: boolean }[] = [];
    vi.stubGlobal(
      'EventSource',
      class {
        closed = false;
        constructor() {
          instances.push(this);
        }
        addEventListener() {}
        close() {
          this.closed = true;
        }
      },
    );
    const view = mount(member, 'en');
    expect(instances.length).toBe(1);
    view.unmount();
    expect(instances[0]?.closed).toBe(true);
    vi.unstubAllGlobals();
  });
});

describe('Shell', () => {
  it('has the five destinations, a skip link and landmarks', () => {
    mount(member, 'en');
    const nav = screen.getAllByRole('navigation');
    expect(nav.length).toBeGreaterThan(0);
    for (const name of ['Home', 'Search', 'My shelf', 'Updates', 'Settings']) {
      expect(screen.getAllByRole('link', { name }).length).toBeGreaterThan(0);
    }
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main');
    expect(screen.getByRole('main')).toBeInTheDocument();
    expect(screen.getByText('shelf page')).toBeInTheDocument();
  });

  it('marks the current destination', () => {
    mount(member, 'en');
    for (const link of screen.getAllByRole('link', { name: 'My shelf' })) {
      expect(link).toHaveAttribute('aria-current', 'page');
    }
    for (const link of screen.getAllByRole('link', { name: 'Home' })) {
      expect(link).not.toHaveAttribute('aria-current');
    }
  });

  it('names both navs os-nav so route changes leave them still', () => {
    mount(member, 'en');
    for (const nav of screen.getAllByRole('navigation')) {
      expect(nav.style.viewTransitionName || nav.getAttribute('style')).toContain('os-nav');
    }
  });

  it('has one indicator per nav, placed on the active item (index 2 of 5)', () => {
    mount(member, 'en');
    const marks = document.querySelectorAll('[data-nav-indicator]');
    expect(marks.length).toBe(2);
    expect((document.querySelector('[data-nav-indicator="side"]') as HTMLElement).style.transform).toBe(
      'translateY(calc(6rem))',
    );
    expect((document.querySelector('[data-nav-indicator="bar"]') as HTMLElement).style.transform).toMatch(
      /translateX\(calc\(2/,
    );
    expect(document.querySelector('nav a [data-nav-indicator]')).toBeNull();
  });

  it('flips the phone indicator direction in RTL', () => {
    mount(member, 'ar');
    const bar = document.querySelector('[data-nav-indicator="bar"]') as HTMLElement;
    expect(bar.style.transform).toMatch(/calc\(-2/);
  });

  it('wraps the page in an os-enter wrapper', () => {
    mount(member, 'en');
    expect(screen.getByText('shelf page').closest('.os-enter')).not.toBeNull();
  });

  it('is RTL with Arabic labels for an Arabic profile', () => {
    mount(owner, 'ar');
    expect(document.documentElement.dir).toBe('rtl');
    expect(screen.getAllByRole('link', { name: 'رفّي' }).length).toBeGreaterThan(0);
  });

  it('switch profile ends the session and opens the picker', async () => {
    const api = mockApi([{ method: 'DELETE', path: '/api/session', status: 204 }]);
    const view = mount(member, 'en');
    view.queryClient.setQueryData(['shelf'], 'x');
    await userEvent.click(screen.getByRole('button', { name: 'Profile menu for Omar' }));
    await userEvent.click(screen.getByRole('menuitem', { name: 'Switch profile' }));
    await screen.findByText('picker reached');
    expect(api.calls.some((c) => c.method === 'DELETE' && c.path === '/api/session')).toBe(true);
    expect(view.queryClient.getQueryData(['shelf'])).toBeUndefined();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    const { container } = mount(owner, language);
    expect(await axeViolations(container)).toEqual([]);
  });
});
