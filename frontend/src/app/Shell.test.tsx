import { act, fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link } from 'react-router';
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
    expect(links.length).toBe(3);
    for (const link of links) expect(link).toHaveAttribute('href', '/updates');
    expect(screen.getAllByText('3').length).toBeGreaterThan(0);
  });

  it('hides the badge at 0', async () => {
    const api = mockApi([summary(0)]);
    mount(member, 'en');
    await vi.waitFor(() => expect(api.calls.some((c) => c.path === '/api/follows/summary')).toBe(true));
    expect(screen.getAllByRole('link', { name: 'Updates' }).length).toBe(3);
    expect(screen.queryByText('0')).toBeNull();
  });

  it('caps the visible count at 99+ but keeps the real count in the name', async () => {
    mockApi([summary(120)]);
    mount(member, 'en');
    expect((await screen.findAllByText('99+')).length).toBe(3);
    expect(screen.getAllByRole('link', { name: 'Updates, 120 unread' }).length).toBe(3);
  });

  it('is RTL with an Arabic plural name', async () => {
    mockApi([summary(3)]);
    mount(member, 'ar');
    expect((await screen.findAllByRole('link', { name: 'التحديثات، 3 تحديثات غير مقروءة' })).length).toBe(3);
    expect(document.documentElement.dir).toBe('rtl');
  });

  it('the 99+ count is LTR in an Arabic UI', async () => {
    mockApi([summary(137)]);
    mount(member, 'ar');
    const chips = await screen.findAllByText('99+');
    expect(chips.length).toBe(3);
    for (const chip of chips) expect(chip).toHaveAttribute('dir', 'ltr');
  });

  it('the Arabic accessible name says تحديثات', async () => {
    mockApi([summary(1)]);
    mount(member, 'ar');
    expect((await screen.findAllByRole('link', { name: 'التحديثات، تحديث واحد غير مقروء' })).length).toBe(3);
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

describe('Shell desktop top bar', () => {
  const bar = () => screen.getByRole('navigation', { name: 'Top bar' });

  it('has every destination: four as words, search as a field that opens it, settings, and the profile menu', async () => {
    mount(member, 'en');
    const links = within(bar()).getAllByRole('link');
    expect(links.map((l) => l.getAttribute('href'))).toEqual([
      '/',
      '/discover',
      '/shelf',
      '/updates',
      '/search',
      '/settings',
    ]);
    expect(within(bar()).getByRole('link', { name: 'Search' })).toHaveTextContent(
      'Search for a book or manga',
    );
    expect(bar().parentElement).toHaveClass('hidden', 'lg:block', 'sticky');
    await userEvent.click(within(bar()).getByRole('button', { name: 'Profile menu for Omar' }));
    expect(within(bar()).getByRole('menuitem', { name: 'Switch profile' })).toBeInTheDocument();
  });

  it('draws the line under the open destination, where that word is', () => {
    vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockReturnValue(240);
    vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(90);
    mount(member, 'en');
    const mark = document.querySelector('[data-nav-indicator="top"]') as HTMLElement;
    expect(mark.style.transform).toBe('translateX(240px)');
    expect(mark.style.width).toBe('90px');
    expect(mark.style.opacity).toBe('1');
  });
});

describe('Shell tablet rail', () => {
  it('has a rail nav at inline-start with five labelled destinations, Discover after Home, and the profile menu', () => {
    mount(member, 'en');
    const rail = screen.getByRole('navigation', { name: 'Navigation rail' });
    const aside = rail.parentElement as HTMLElement;
    expect(aside.className).toContain('sm:flex');
    expect(aside.className).toContain('lg:hidden');
    expect(aside.className).toContain('sm:w-20');
    const links = within(rail).getAllByRole('link');
    expect(links.map((l) => l.textContent)).toEqual(['Home', 'Discover', 'Search', 'My shelf', 'Updates']);
    for (const l of links) expect(l.className).toContain('min-h-14');
    expect(within(aside).getAllByRole('button', { name: /Profile menu/ }).length).toBe(1);
    expect(rail).toHaveStyle({ viewTransitionName: 'os-nav' });
  });

  it('the phone bar indicator is one fifth wide, one slot per destination', () => {
    mount(member, 'en');
    expect((document.querySelector('[data-nav-indicator="bar"]') as HTMLElement).className).toContain(
      'w-1/5',
    );
  });

  it('the phone bar is shown only below 640 px and main has no bar padding from there', () => {
    mount(member, 'en');
    expect(screen.getByRole('navigation', { name: 'Main' }).className).toContain('sm:hidden');
    expect(screen.getByRole('main').className).toContain('sm:pb-0');
  });

  it('opens the same profile menu from the rail', async () => {
    mount(member, 'en');
    const rail = screen.getByRole('navigation', { name: 'Navigation rail' }).parentElement as HTMLElement;
    const buttons = within(rail).getAllByRole('button', { name: 'Profile menu for Omar' });
    await userEvent.click(buttons[0] as HTMLElement);
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual([
      'Settings',
      'Downloads',
      'Following',
      'Switch profile',
    ]);
  });
});

describe('Shell phone bar on scroll', () => {
  const page = (y: number) => {
    Object.defineProperty(window, 'scrollY', { value: y, configurable: true });
    window.dispatchEvent(new Event('scroll'));
  };
  beforeEach(() => {
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => {
      cb(0);
      return 1;
    });
    Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true });
    Object.defineProperty(document.documentElement, 'scrollHeight', { value: 4000, configurable: true });
    Object.defineProperty(window, 'scrollY', { value: 0, configurable: true });
  });
  afterEach(() => vi.unstubAllGlobals());
  const bar = () => screen.getByRole('navigation', { name: 'Main' });

  it('is shown at first', () => {
    mount(member, 'en');
    expect(bar()).toHaveAttribute('data-hidden', 'false');
  });

  it('steps aside on scroll down and returns on scroll up', () => {
    mount(member, 'en');
    act(() => page(300));
    expect(bar()).toHaveAttribute('data-hidden', 'true');
    expect(bar().style.transform).toBe('translateY(100%)');
    act(() => page(250));
    expect(bar()).toHaveAttribute('data-hidden', 'false');
    expect(bar().style.transform).toBe('');
  });

  it('comes back when focus moves into it', async () => {
    mount(member, 'en');
    act(() => page(300));
    expect(bar()).toHaveAttribute('data-hidden', 'true');
    act(() => within(bar()).getByRole('link', { name: 'Search' }).focus());
    expect(bar()).toHaveAttribute('data-hidden', 'false');
    act(() => (document.activeElement as HTMLElement).blur());
    expect(bar()).toHaveAttribute('data-hidden', 'true');
  });
});

describe('Shell', () => {
  it('has the five destinations, a skip link and landmarks', () => {
    mount(member, 'en');
    const nav = screen.getAllByRole('navigation');
    expect(nav.length).toBeGreaterThan(0);
    for (const name of ['Home', 'Search', 'Discover', 'My shelf', 'Updates']) {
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

  it('counts Following as a part of Updates: the ribbon and the current mark stay on Updates', () => {
    renderWithProviders(<Shell />, {
      route: '/following',
      path: '/',
      language: 'en',
      session: sessionFor(member),
      routes: [{ path: '/following', element: <Shell />, children: [{ index: true, element: <p>rows</p> }] }],
    });
    for (const link of screen.getAllByRole('link', { name: 'Updates' }))
      expect(link).toHaveAttribute('aria-current', 'true');
    const bar = document.querySelector('[data-nav-indicator="bar"]') as HTMLElement;
    expect(bar.style.transform).toMatch(/calc\(4/);
    expect(bar.style.opacity).toBe('1');
  });

  it('names the top bar, the rail nav and the bottom bar os-nav (never nested), so route changes leave them still', () => {
    const { container } = mount(member, 'en');
    const named = Array.from(container.querySelectorAll<HTMLElement>('[style*="os-nav"]'));
    expect(named.length).toBe(3);
    expect(container.querySelector('header')?.getAttribute('style')).toContain('os-nav');
    expect(screen.getByRole('navigation', { name: 'Top bar' }).getAttribute('style') ?? '').not.toContain(
      'os-nav',
    );
  });

  it('has one indicator per nav, placed on the active item (index 3 of 6)', () => {
    mount(member, 'en');
    const marks = document.querySelectorAll('[data-nav-indicator]');
    expect(marks.length).toBe(3);
    expect((document.querySelector('[data-nav-indicator="bar"]') as HTMLElement).style.transform).toMatch(
      /translateX\(calc\(3/,
    );
    expect((document.querySelector('[data-nav-indicator="rail"]') as HTMLElement).style.transform).toBe(
      'translateY(calc(12rem))',
    );
    expect(document.querySelector('nav a [data-nav-indicator]')).toBeNull();
  });

  it('flips the phone indicator direction in RTL', () => {
    mount(member, 'ar');
    const bar = document.querySelector('[data-nav-indicator="bar"]') as HTMLElement;
    expect(bar.style.transform).toMatch(/calc\(-3/);
  });

  it('wraps the page in a fade-only wrapper when View Transitions are unavailable', () => {
    mount(member, 'en');
    expect(screen.getByText('shelf page').closest('.os-enter-fade')).not.toBeNull();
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
    await userEvent.click(screen.getAllByRole('button', { name: 'Profile menu for Omar' })[0] as HTMLElement);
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

describe('Shell review fixes', () => {
  it('A1: no element inside the top bar carries the os-nav transition name', async () => {
    mockApi([summary(0)]);
    const { container } = mount(member, 'en');
    await screen.findAllByRole('link', { name: 'Updates' });
    const aside = container.querySelector('header');
    expect(aside).not.toBeNull();
    const named = [aside as Element, ...Array.from((aside as Element).querySelectorAll('*'))].filter(
      (el) => (el as HTMLElement).style.viewTransitionName === 'os-nav',
    );
    expect(named.length).toBeLessThanOrEqual(1);
    const all = Array.from(container.querySelectorAll<HTMLElement>('*')).filter(
      (el) => el.style.viewTransitionName === 'os-nav',
    );
    // aside, rail nav and bottom bar: one per breakpoint, never nested
    expect(all.some((a) => all.some((b) => a !== b && a.contains(b)))).toBe(false);
  });

  it('A2: switching a settings section keeps the same page wrapper', async () => {
    mockApi([summary(0)]);
    renderWithProviders(<Shell />, {
      route: '/settings/profile',
      path: '/',
      language: 'en',
      session: sessionFor(owner),
      routes: [
        {
          path: '/settings',
          element: <Shell />,
          children: [
            { path: 'profile', element: <Link to="/settings/reading">go profile</Link> },
            { path: 'reading', element: <h1>reading</h1> },
          ],
        },
      ],
    });
    const main = document.getElementById('main') as HTMLElement;
    const wrapper = main.firstElementChild;
    await userEvent.click(await screen.findByText('go profile'));
    await screen.findByText('reading');
    expect(main.firstElementChild).toBe(wrapper);
  });

  it('A4: without View Transitions the wrapper uses the fade-only fallback; with them it has none', async () => {
    mockApi([summary(0)]);
    mount(member, 'en');
    await screen.findAllByRole('link', { name: 'Updates' });
    expect(document.getElementById('main')?.firstElementChild).toHaveClass('os-enter-fade');
    document.startViewTransition = (() => ({})) as never;
    try {
      document.body.innerHTML = '';
      mount(member, 'en');
      await screen.findAllByRole('link', { name: 'Updates' });
      expect(document.getElementById('main')?.firstElementChild).not.toHaveClass('os-enter-fade');
    } finally {
      delete (document as { startViewTransition?: unknown }).startViewTransition;
    }
  });
});

describe('«/» goes to search', () => {
  const setup = () => {
    mockApi([summary(0)]);
    renderWithProviders(<Shell />, {
      route: '/shelf',
      path: '/',
      language: 'en',
      session: sessionFor(member),
      routes: [
        {
          element: <Shell />,
          children: [
            { path: '/shelf', element: <input aria-label="filter" /> },
            { path: '/search', element: <input aria-label="query" data-search-field /> },
          ],
        },
      ],
    });
  };

  it('opens search, also with an Arabic keyboard, and then puts the cursor in the field', async () => {
    setup();
    await screen.findByLabelText('filter');
    fireEvent.keyDown(document.body, { key: 'ظ', code: 'Slash' });
    const field = await screen.findByLabelText('query');
    fireEvent.keyDown(document.body, { key: '/', code: 'Slash' });
    expect(field).toHaveFocus();
  });

  it('is an ordinary character while typing', async () => {
    setup();
    fireEvent.keyDown(await screen.findByLabelText('filter'), { key: '/', code: 'Slash' });
    expect(screen.queryByLabelText('query')).toBeNull();
  });
});
