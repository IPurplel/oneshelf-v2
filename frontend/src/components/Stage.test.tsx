import { act, renderHook } from '@testing-library/react';
import { dominantCoverColour } from '../lib/coverTint';
import { useCoverColour } from './Stage';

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
