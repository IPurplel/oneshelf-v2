import { useEffect, useRef, useState } from 'react';

/** One polite live-region announcement per second at most (DESIGN §11, UX-A11Y-004). */
export function useThrottledText(text: string, intervalMs = 1000): string {
  const [spoken, setSpoken] = useState('');
  const lastAt = useRef(0);
  useEffect(() => {
    if (!text) return;
    const wait = Math.max(0, lastAt.current + intervalMs - Date.now());
    const id = setTimeout(() => {
      lastAt.current = Date.now();
      setSpoken(text);
    }, wait);
    return () => clearTimeout(id);
  }, [text, intervalMs]);
  return spoken;
}
