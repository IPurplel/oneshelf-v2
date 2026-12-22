import { type RefObject, useLayoutEffect, useState } from 'react';

/** How many items fill `rows` whole rows of a cover grid, so a preview never ends in a half-empty line.
 * null until measured, and while the element is not a grid (phones scroll the same list sideways). */
export function useFullRows(
  grid: RefObject<HTMLElement | null>,
  rows: number,
  active: boolean,
): number | null {
  const [count, setCount] = useState<number | null>(null);
  useLayoutEffect(() => {
    const el = grid.current;
    if (!active || !el) return;
    const measure = () => {
      const style = getComputedStyle(el);
      const columns = style.gridTemplateColumns?.split(' ').filter((c) => c.endsWith('px')).length;
      setCount(style.display === 'grid' && columns ? columns * rows : null);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [grid, rows, active]);
  return count;
}
