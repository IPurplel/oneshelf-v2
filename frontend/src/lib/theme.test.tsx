import { act, renderHook } from '@testing-library/react';
import { useTheme } from './theme';

describe('useTheme', () => {
  it('defaults to system and resolves to light when the OS is light', () => {
    const { result } = renderHook(() => useTheme());
    expect(result.current.theme).toBe('system');
    expect(document.documentElement.dataset.theme).toBe('light');
  });

  it('applies and persists an explicit choice', () => {
    const { result } = renderHook(() => useTheme());
    act(() => result.current.setTheme('dark'));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(localStorage.getItem('oneshelf.theme')).toBe('dark');
  });

  it('reads the stored choice', () => {
    localStorage.setItem('oneshelf.theme', 'dark');
    const { result } = renderHook(() => useTheme());
    expect(result.current.theme).toBe('dark');
    expect(document.documentElement.dataset.theme).toBe('dark');
  });

  it('follows prefers-color-scheme in system mode', () => {
    const listeners: ((e: { matches: boolean }) => void)[] = [];
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (q: string) =>
        ({
          matches: true,
          media: q,
          addEventListener: (_: string, l: (e: { matches: boolean }) => void) => listeners.push(l),
          removeEventListener() {},
        }) as unknown as MediaQueryList,
    );
    renderHook(() => useTheme());
    expect(document.documentElement.dataset.theme).toBe('dark');
    act(() => {
      for (const l of listeners) l({ matches: false });
    });
    expect(document.documentElement.dataset.theme).toBe('light');
    vi.restoreAllMocks();
  });
});
