import { act, renderHook, screen } from '@testing-library/react';
import { dominantCoverColour } from '../lib/coverTint';
import { renderWithProviders } from '../test';
import { Stage, useCoverColour } from './Stage';

vi.mock('../lib/coverTint', () => ({ dominantCoverColour: vi.fn(() => 'red') }));

describe('useCoverColour', () => {
  it("drops the colour of the last book as soon as another one's cover is shown", () => {
    const { result, rerender } = renderHook(({ id }) => useCoverColour(id), { initialProps: { id: 'a' } });
    expect(result.current.tint).toBeNull();
    act(() => result.current.onImage(new Image()));
    expect(dominantCoverColour).toHaveBeenCalled();
    expect(result.current.tint).toBe('red');
    rerender({ id: 'b' });
    expect(result.current.tint).toBeNull();
  });
});

describe('Stage foot', () => {
  const show = (place?: { value: number | null; label: string }) =>
    renderWithProviders(
      <Stage tint={null} {...(place ? { place } : {})}>
        <p>One Piece</p>
      </Stage>,
      { language: 'ar' },
    );

  it('draws how far the book is read along its lower edge, outside the stage colours', () => {
    show({ value: 0.4, label: 'Read' });
    const line = screen.getByRole('progressbar', { name: 'Read' });
    expect(line).toHaveAttribute('aria-valuenow', '40');
    expect(line.closest('.os-stage')).toBeNull();
  });

  it('has no line for a book not begun, or without a place', () => {
    show({ value: null, label: 'Read' });
    expect(screen.queryByRole('progressbar')).toBeNull();
    show();
    expect(screen.queryByRole('progressbar')).toBeNull();
  });
});
