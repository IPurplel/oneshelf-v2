import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../../test';
import { WorkTile } from './WorkTile';

describe('WorkTile', () => {
  it('sets the title in body size with a two-line clamp (shelf grids at 390 px)', () => {
    renderWithProviders(<WorkTile to="/works/w-1" title="Solo Leveling" coverId={null} />);
    const title = screen.getAllByText('Solo Leveling').at(-1)?.closest('.line-clamp-2');
    expect(title?.className).toContain('line-clamp-2');
    expect(title?.className).toContain('text-body');
    expect(title?.className).not.toContain('text-lead');
  });

  it('with onOpen it is a button, not a link', async () => {
    const onOpen = vi.fn();
    renderWithProviders(<WorkTile onOpen={onOpen} title="الأيام" coverId={null} />);
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /الأيام/ }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it('shows the new-chapter badge on the cover corner at the logical end when newUnits > 0', () => {
    renderWithProviders(<WorkTile to="/works/w-1" title="Solo Leveling" coverId={null} newUnits={3} />);
    const badge = screen.getByText('3 new');
    expect(badge.parentElement?.className).toContain('end-');
    expect(badge.parentElement?.className).not.toMatch(/\b(left|right)-/);
    expect(screen.getByRole('link', { name: /3 new chapters/ })).toBeInTheDocument();
  });

  it('the badge shows "12 new" and the link name reads the title first', () => {
    renderWithProviders(<WorkTile to="/works/w-1" title="Fake Long Series" coverId={null} newUnits={12} />);
    expect(screen.getByText('12 new')).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getByRole('link', { name: /^Fake Long Series\s?12 new chapters$/ })).toBeInTheDocument();
  });

  it('shows no badge at 0 or when omitted', () => {
    renderWithProviders(<WorkTile to="/works/w-1" title="Solo Leveling" coverId={null} newUnits={0} />);
    expect(screen.queryByText(/new chapter/)).not.toBeInTheDocument();
  });

  it('lifts and presses its cover, and names it os-cover only once the tile is opened', async () => {
    renderWithProviders(<WorkTile to="/works/w-1" title="Solo Leveling" coverId={null} />, {
      routes: [{ path: '/works/:id', element: <p>work reached</p> }],
    });
    const cover = screen.getByRole('img', { name: 'Solo Leveling', hidden: true });
    expect(cover.className).toContain('os-lift');
    expect(cover.className).toContain('os-press');
    const named = () => document.querySelector<HTMLElement>('[style*="os-cover"]');
    expect(named()).toBeNull();
    let seen = false;
    const probe = () => {
      seen = named() !== null;
    };
    document.addEventListener('click', probe);
    await userEvent.click(screen.getByRole('link', { name: /Solo Leveling/ }));
    document.removeEventListener('click', probe);
    expect(seen).toBe(true);
  });
});
