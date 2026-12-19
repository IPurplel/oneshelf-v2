import { useCallback, useEffect, useRef, useState } from 'react';

export const CHROME_HIDE_MS = 3000;

/** Chrome visibility: hidden by default (DESIGN §7), shown on demand, auto-hides after 3 s unless held. */
export function useChrome(hold: boolean) {
  const [visible, setVisible] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clear = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  }, []);
  const arm = useCallback(() => {
    clear();
    timer.current = setTimeout(() => setVisible(false), CHROME_HIDE_MS);
  }, [clear]);

  const show = useCallback(() => setVisible(true), []);
  const hide = useCallback(() => setVisible(false), []);
  const toggle = useCallback(() => setVisible((v) => !v), []);
  /** pointer or focus activity inside the chrome restarts the countdown */
  const touch = useCallback(() => {
    if (visible) arm();
  }, [visible, arm]);

  useEffect(() => {
    if (!visible || hold) {
      clear();
      return;
    }
    arm();
    return clear;
  }, [visible, hold, arm, clear]);

  return { visible, show, hide, toggle, touch };
}
