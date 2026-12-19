import { useCallback, useEffect, useRef, useState } from 'react';

const MIN_GAP_MS = 1000;

/** One polite live region per screen, at most one announcement a second (DESIGN §12, UX-A11Y-004). A message that
 * arrives inside the gap replaces the one waiting; it is spoken when the gap ends. */
export function useAnnouncer() {
  const [message, setMessage] = useState('');
  const last = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const announce = useCallback((text: string) => {
    if (timer.current) clearTimeout(timer.current);
    const wait = Math.max(0, last.current + MIN_GAP_MS - Date.now());
    const speak = () => {
      timer.current = null;
      last.current = Date.now();
      setMessage(text);
    };
    if (wait === 0) speak();
    else timer.current = setTimeout(speak, wait);
  }, []);
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );
  return { message, announce };
}

export function LiveAnnouncer({ message }: { message: string }) {
  return (
    <p data-testid="live-announcer" role="status" aria-live="polite" className="sr-only">
      {message}
    </p>
  );
}
