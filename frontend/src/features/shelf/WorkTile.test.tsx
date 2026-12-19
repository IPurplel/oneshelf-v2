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
});
