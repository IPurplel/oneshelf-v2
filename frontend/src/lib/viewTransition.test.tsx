import { renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router';
import { COVER_TRANSITION, coverTransitionStyle, useViewTransitionNavigate } from './viewTransition';

const navigateSpy = vi.fn();
vi.mock('react-router', async (orig) => ({
  ...(await orig<typeof import('react-router')>()),
  useNavigate: () => navigateSpy,
}));

describe('viewTransition helpers', () => {
  it('names the shared cover transition os-cover', () => {
    expect(COVER_TRANSITION).toBe('os-cover');
  });

  it('marks an element only while active', () => {
    expect(coverTransitionStyle(true)).toEqual({ viewTransitionName: 'os-cover' });
    expect(coverTransitionStyle(false)).toBeUndefined();
  });

  it('navigates with viewTransition: true and keeps caller options', () => {
    const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter>{children}</MemoryRouter>;
    const { result } = renderHook(() => useViewTransitionNavigate(), { wrapper });
    result.current('/work/1');
    result.current('/work/2', { replace: true });
    result.current(-1);
    expect(navigateSpy).toHaveBeenNthCalledWith(1, '/work/1', { viewTransition: true });
    expect(navigateSpy).toHaveBeenNthCalledWith(2, '/work/2', { replace: true, viewTransition: true });
    expect(navigateSpy).toHaveBeenNthCalledWith(3, -1);
  });
});
