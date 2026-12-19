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

describe('Shell', () => {
  it('has the four destinations, a skip link and landmarks', () => {
    mount(member, 'en');
    const nav = screen.getAllByRole('navigation');
    expect(nav.length).toBeGreaterThan(0);
    for (const name of ['Home', 'Search', 'My shelf', 'Settings']) {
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
    expect(api.calls[0]?.method).toBe('DELETE');
    expect(view.queryClient.getQueryData(['shelf'])).toBeUndefined();
  });

  it.each(['ar', 'en'] as const)('passes axe (%s)', async (language) => {
    const { container } = mount(owner, language);
    expect(await axeViolations(container)).toEqual([]);
  });
});
