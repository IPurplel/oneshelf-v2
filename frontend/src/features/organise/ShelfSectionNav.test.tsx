import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test';
import { axeViolations } from '../../test/axe';
import { ShelfSectionNav } from './ShelfSectionNav';

describe.each(['ar', 'en'] as const)('ShelfSectionNav (%s)', (language) => {
  it('links the shelf, collections and history, marks the current one, passes axe', async () => {
    const { container } = renderWithProviders(<ShelfSectionNav />, {
      language,
      route: '/shelf/collections',
      path: '/shelf/collections',
    });
    const names = language === 'en' ? ['Shelf', 'Collections', 'History'] : ['الرف', 'المجموعات', 'السجل'];
    const links = names.map((name) => screen.getByRole('link', { name }));
    expect(links.map((l) => l.getAttribute('href'))).toEqual([
      '/shelf',
      '/shelf/collections',
      '/shelf/history',
    ]);
    expect(links[1]).toHaveAttribute('aria-current', 'page');
    expect(links[0]).not.toHaveAttribute('aria-current');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('ShelfSectionNav on a smart shelf', () => {
  it('marks Collections as current', () => {
    renderWithProviders(<ShelfSectionNav />, {
      language: 'en',
      route: '/shelf/smart/s-1',
      path: '/shelf/smart/:id',
    });
    expect(screen.getByRole('link', { name: 'Collections' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Shelf' })).not.toHaveAttribute('aria-current');
  });
});
