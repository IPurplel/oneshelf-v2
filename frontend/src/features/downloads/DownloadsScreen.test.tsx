import { screen } from '@testing-library/react';
import { member, owner, renderWithProviders, sessionFor } from '../../test';
import DownloadsScreen from './DownloadsScreen';

describe('DownloadsScreen (phase-3 stub)', () => {
  it.each([
    ['en', 'Downloads', member],
    ['ar', 'التنزيلات', owner],
  ] as const)('shows its title in %s', async (language, title, who) => {
    renderWithProviders(<DownloadsScreen />, {
      route: '/downloads',
      path: '/downloads',
      language,
      session: sessionFor(who),
    });
    expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument();
  });
});
