import { screen } from '@testing-library/react';
import FollowingScreen from '../features/following/FollowingScreen';
import UpdatesScreen from '../features/updates/UpdatesScreen';
import { renderWithProviders } from '../test';
import { routes } from './routes';

const screens = () => routes.flatMap((r) => r.children ?? []);
const shellChildren = () =>
  screens().find((r) => r.children?.some((c) => c.path === 'shelf'))?.children ?? [];

describe('phase-4 routes (P4-0)', () => {
  it('serves /updates and /following inside the shell', () => {
    const paths = shellChildren().map((c) => c.path);
    expect(paths).toContain('updates');
    expect(paths).toContain('following');
  });

  it.each([
    [UpdatesScreen, 'Updates', 'التحديثات'],
    [FollowingScreen, 'Following', 'المتابَعة'],
  ])('the stub screen has its title in both languages', (Screen, en, ar) => {
    const view = renderWithProviders(<Screen />, { language: 'en' });
    expect(screen.getByRole('heading', { level: 1, name: en })).toBeInTheDocument();
    view.unmount();
    renderWithProviders(<Screen />, { language: 'ar' });
    expect(screen.getByRole('heading', { level: 1, name: ar })).toBeInTheDocument();
  });
});
