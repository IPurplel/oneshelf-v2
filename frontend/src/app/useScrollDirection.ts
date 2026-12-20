import { useEffect, useState } from 'react';

export type ScrollDirection = 'up' | 'down';

const HYSTERESIS = 8; // px of travel before the direction flips
const MIN_OFFSET = 64; // px scrolled before the page counts as "scrolling down"
const END_SLACK = 2; // px from the bottom that counts as the page end

/**
 * 'down' while the window scrolls down past 64 px; 'up' otherwise (any upward scroll, the page end, the top, or a
 * document shorter than two viewports). rAF-throttled, passive listener, 8 px hysteresis (DESIGN §7.1).
 */
export function useScrollDirection(): ScrollDirection {
  const [direction, setDirection] = useState<ScrollDirection>('up');
  useEffect(() => {
    let anchor = window.scrollY;
    let heading: ScrollDirection = 'up';
    let ticking = false;
    const update = () => {
      ticking = false;
      const y = window.scrollY;
      const doc = document.documentElement.scrollHeight;
      const view = window.innerHeight;
      if (y - anchor > HYSTERESIS) {
        heading = 'down';
        anchor = y;
      } else if (anchor - y > HYSTERESIS) {
        heading = 'up';
        anchor = y;
      }
      const atEnd = y + view >= doc - END_SLACK;
      const hide = heading === 'down' && y > MIN_OFFSET && !atEnd && doc >= view * 2;
      setDirection(hide ? 'down' : 'up');
    };
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(update);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);
  return direction;
}
