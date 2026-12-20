import { type CSSProperties, useCallback } from 'react';
import { type NavigateOptions, type To, useNavigate } from 'react-router';

/** Shared-element name for a cover that becomes the work page's cover (life.css styles `os-cover`). */
export const COVER_TRANSITION = 'os-cover';

/**
 * Style for the one element that carries the cover name. A view-transition name must be unique on the page, so only
 * the tapped cover is marked, just before navigation (set state, then navigate); every other cover stays unnamed.
 */
export function coverTransitionStyle(active: boolean): CSSProperties | undefined {
  return active ? { viewTransitionName: COVER_TRANSITION } : undefined;
}

/** `useNavigate` that animates the route change with the View Transitions API (a no-op where unsupported). */
export function useViewTransitionNavigate() {
  const navigate = useNavigate();
  return useCallback(
    (to: To | number, options?: NavigateOptions) => {
      if (typeof to === 'number') return navigate(to);
      return navigate(to, { ...options, viewTransition: true });
    },
    [navigate],
  );
}
