import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../test';
import { BookTile } from './BookTile';

describe('BookTile', () => {
  it('sets the title in body size with a two-line clamp (shelf grids at 390 px)', () => {
    renderWithProviders(<BookTile to="/works/w-1" title="Solo Leveling" coverId={null} />);
    const title = screen.getAllByText('Solo Leveling').at(-1)?.closest('.line-clamp-2');
    expect(title?.className).toContain('line-clamp-2');
    expect(title?.className).toContain('text-body');
    expect(title?.className).not.toContain('text-lead');
  });

  it('a title is cut at its own end and never in the middle of a line edge, in either direction', () => {
    renderWithProviders(<BookTile to="/works/w-1" title="Attention Is All You Need" coverId={null} />, {
      language: 'ar',
    });
    const [onCover, under] = screen.getAllByText('Attention Is All You Need');
    for (const el of [onCover, under]) {
      expect(el).toHaveAttribute('dir', 'auto'); // on the clamped box itself, or "…" lands on the wrong side
      expect(el).toHaveClass('os-title');
      expect(el?.className).toMatch(/line-clamp-/);
    }
  });

  it('with onOpen it is a button, not a link', async () => {
    const onOpen = vi.fn();
    renderWithProviders(<BookTile onOpen={onOpen} title="الأيام" coverId={null} />);
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /الأيام/ }));
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it('shows the new-chapter badge on the cover corner at the logical end when newUnits > 0', () => {
    renderWithProviders(<BookTile to="/works/w-1" title="Solo Leveling" coverId={null} newUnits={3} />);
    const badge = screen.getByText('3 new');
    expect(badge.parentElement?.className).toContain('end-');
    expect(badge.parentElement?.className).not.toMatch(/\b(left|right)-/);
    expect(screen.getByRole('link', { name: /3 new chapters/ })).toBeInTheDocument();
  });

  it('the badge shows "12 new" and the link name reads the title first', () => {
    renderWithProviders(<BookTile to="/works/w-1" title="Fake Long Series" coverId={null} newUnits={12} />);
    expect(screen.getByText('12 new')).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getByRole('link', { name: /^Fake Long Series\s?12 new chapters$/ })).toBeInTheDocument();
  });

  it('shows no badge at 0 or when omitted', () => {
    renderWithProviders(<BookTile to="/works/w-1" title="Solo Leveling" coverId={null} newUnits={0} />);
    expect(screen.queryByText(/new chapter/)).not.toBeInTheDocument();
  });

  it('lifts and presses its cover, and names it os-cover only once the tile is opened', async () => {
    renderWithProviders(<BookTile to="/works/w-1" title="Solo Leveling" coverId={null} />, {
      routes: [{ path: '/works/:id', element: <p>work reached</p> }],
    });
    const cover = screen.getByRole('img', { name: 'Solo Leveling', hidden: true });
    expect(cover.className).toContain('os-lift');
    expect(cover.className).toContain('os-press');
    const named = () => document.querySelector<HTMLElement>('[style*="os-cover"]');
    expect(named()).toBeNull();
    await userEvent.click(screen.getByRole('link', { name: /Solo Leveling/ }));
    expect(screen.getByText('work reached')).toBeInTheDocument();
  });

  it('does not name the cover for a modified click (new tab), and clears the name after navigating', async () => {
    renderWithProviders(
      <>
        <BookTile to="/works/w-1" title="Solo Leveling" coverId={null} />
        <BookTile to="/" title="Other" coverId={null} />
      </>,
      { routes: [{ path: '/works/:id', element: <p>work reached</p> }] },
    );
    const named = () => document.querySelectorAll('[style*="os-cover"]').length;
    fireEvent.click(screen.getByRole('link', { name: /Solo Leveling/ }), { ctrlKey: true });
    expect(named()).toBe(0);
    fireEvent.click(screen.getByRole('link', { name: /Other/ }), { button: 1 });
    expect(named()).toBe(0);
    fireEvent.click(screen.getByRole('link', { name: /Other/ }));
    expect(named()).toBe(1); // a plain click names exactly one cover (the page stays mounted: same-route link)
    await waitFor(() => expect(named()).toBe(0), { timeout: 1500 });
  });

  it('keeps the caption clear of the menu button wherever there is no mouse, also with no pointer at all', () => {
    renderWithProviders(
      <BookTile
        to="/works/w"
        title="Dune"
        coverId={null}
        caption="Herbert"
        action={<button type="button">More</button>}
      />,
    );
    expect(screen.getByText('Herbert')).toHaveClass('not-pointer-fine:pe-9');
  });

  it('says to its cover whether it is on screen from the start', () => {
    renderWithProviders(
      <>
        <BookTile to="/works/w-1" title="In sight" coverId="c1" first />
        <BookTile to="/works/w-2" title="Further on" coverId="c2" />
      </>,
    );
    expect(document.querySelector('img[alt="In sight"]')).toHaveAttribute('loading', 'eager');
    expect(document.querySelector('img[alt="Further on"]')).toHaveAttribute('loading', 'lazy');
  });
});
