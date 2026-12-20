import { act, renderHook } from '@testing-library/react';
import { useScrollDirection } from './useScrollDirection';

function setPage(opts: { y?: number; height?: number; viewport?: number }) {
  if (opts.viewport !== undefined)
    Object.defineProperty(window, 'innerHeight', { value: opts.viewport, configurable: true });
  if (opts.height !== undefined)
    Object.defineProperty(document.documentElement, 'scrollHeight', {
      value: opts.height,
      configurable: true,
    });
  if (opts.y !== undefined) Object.defineProperty(window, 'scrollY', { value: opts.y, configurable: true });
}
const scrollTo = (y: number) =>
  act(() => {
    setPage({ y });
    window.dispatchEvent(new Event('scroll'));
  });

describe('useScrollDirection', () => {
  beforeEach(() => {
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => {
      cb(0);
      return 1;
    });
    setPage({ y: 0, height: 3000, viewport: 800 });
  });
  afterEach(() => vi.unstubAllGlobals());

  it('starts up', () => {
    expect(renderHook(() => useScrollDirection()).result.current).toBe('up');
  });

  it('turns down after scrolling down past 64 px', () => {
    const { result } = renderHook(() => useScrollDirection());
    scrollTo(40);
    expect(result.current).toBe('up');
    scrollTo(120);
    expect(result.current).toBe('down');
  });

  it('ignores movements under the 8 px hysteresis', () => {
    const { result } = renderHook(() => useScrollDirection());
    scrollTo(200);
    expect(result.current).toBe('down');
    scrollTo(195);
    expect(result.current).toBe('down');
    scrollTo(180);
    expect(result.current).toBe('up');
  });

  it('comes back up on any scroll up', () => {
    const { result } = renderHook(() => useScrollDirection());
    scrollTo(500);
    scrollTo(480);
    expect(result.current).toBe('up');
  });

  it('is up at the end of the page', () => {
    const { result } = renderHook(() => useScrollDirection());
    scrollTo(500);
    expect(result.current).toBe('down');
    scrollTo(2200); // 2200 + 800 = 3000
    expect(result.current).toBe('up');
  });

  it('never goes down on a document shorter than two viewports', () => {
    setPage({ height: 1500, viewport: 800 });
    const { result } = renderHook(() => useScrollDirection());
    scrollTo(300);
    expect(result.current).toBe('up');
  });

  it('removes its listener on unmount', () => {
    const remove = vi.spyOn(window, 'removeEventListener');
    renderHook(() => useScrollDirection()).unmount();
    expect(remove).toHaveBeenCalledWith('scroll', expect.any(Function));
  });
});
