import { type ReactNode, useEffect, useState } from 'react';

/** Renders its children (a static skeleton of the real layout) only after `ms` of waiting: under 400 ms show
 * nothing new, so a fast answer never flashes a placeholder (DESIGN §9). */
export function Pending({ children, ms = 400 }: { children: ReactNode; ms?: number }) {
  const [late, setLate] = useState(false);
  useEffect(() => {
    const id = setTimeout(() => setLate(true), ms);
    return () => clearTimeout(id);
  }, [ms]);
  return late ? children : null;
}
