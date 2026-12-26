import { useEffect, useState } from 'react';

/** The `lg` variant (styles/index.css) and Tailwind's `xl` (DESIGN §5.6), for layouts that change structure and not only
 * size. A window narrower than 1024 px has the desktop layout too when it is used with a mouse; a tablet keeps its own. */
export const DESKTOP = '(min-width: 1024px), (min-width: 768px) and (pointer: fine)';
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
