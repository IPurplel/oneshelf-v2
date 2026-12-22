import { useEffect, useState } from 'react';

/** Tailwind's `lg` and `xl` (DESIGN §5.6), for layouts that change structure and not only size. */
export const DESKTOP = '(min-width: 1024px)';
export const WIDE = '(min-width: 1280px)';

export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const list = window.matchMedia(query);
    const update = () => setMatches(list.matches);
    update();
    list.addEventListener('change', update);
    return () => list.removeEventListener('change', update);
  }, [query]);
  return matches;
}
