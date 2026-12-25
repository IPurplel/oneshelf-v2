import { ChevronLeft, ChevronRight } from 'lucide-react';
import { type RefObject, useCallback, useLayoutEffect, useRef, useState } from 'react';
import { useT } from '../i18n';
import { cx } from '../lib/cx';
import { IconButton } from './IconButton';

/** Shares of the visible width one press moves, so the last covers seen stay in sight as the first ones. */
const STEP = 0.85;

interface Arrows {
  /** the row is wider than its box */
  scrolls: boolean;
  atStart: boolean;
  atEnd: boolean;
  go: (step: 1 | -1) => void;
}

/** Arrow buttons for a row that scrolls sideways on a desktop: put `ref` on the scroller, spread `arrows` on RowArrows. */
export function useRowArrows<E extends HTMLElement>(): { ref: RefObject<E | null>; arrows: Arrows } {
  const { dir } = useT();
  const ref = useRef<E>(null);
  const [scroller, setScroller] = useState<E | null>(null);
  const [state, setState] = useState({ scrolls: false, atStart: true, atEnd: false });
  const measure = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const x = Math.abs(el.scrollLeft); // negative in RTL
    const max = el.scrollWidth - el.clientWidth;
    const next = { scrolls: max > 1, atStart: x <= 1, atEnd: x >= max - 1 };
    setState((old) =>
      old.scrolls === next.scrolls && old.atStart === next.atStart && old.atEnd === next.atEnd ? old : next,
    );
  }, []);
  // every render: the number of covers may have changed, which no observer of the box reports, and the scroller itself may
  // be another element (Discover mounts a new one for each site)
  useLayoutEffect(() => {
    setScroller(ref.current);
    measure();
  });
  useLayoutEffect(() => {
    const el = scroller;
    if (!el) return;
    el.addEventListener('scroll', measure, { passive: true });
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => {
      el.removeEventListener('scroll', measure);
      observer.disconnect();
    };
  }, [measure, scroller]);
  const go = (step: 1 | -1) => {
    const el = ref.current;
    if (!el) return;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const by: ScrollToOptions = { behavior: still ? 'auto' : 'smooth' };
    by.left = step * (dir === 'rtl' ? -1 : 1) * el.clientWidth * STEP;
    el.scrollBy(by);
  };
  return { ref, arrows: { ...state, go } };
}

/** The pair of arrows above a row, side by side at its end (desktop only; touch swipes). An arrow with nowhere to go stays
 * in place and focusable. */
export function RowArrows({
  name,
  scrolls,
  atStart,
  atEnd,
  go,
  className,
}: Arrows & { name: string; className?: string }) {
  const { t } = useT();
  if (!scrolls) return null;
  const arrow = (step: 1 | -1, label: string, off: boolean) => (
    <IconButton
      label={label}
      icon={step > 0 ? ChevronRight : ChevronLeft}
      mirrorInRtl
      tipAtEnd
      {...(off ? { 'aria-disabled': true } : {})}
      onClick={() => {
        if (!off) go(step);
      }}
      className={cx(
        'border',
        off ? 'cursor-default border-border text-text-muted/50' : 'border-border-strong',
      )}
    />
  );
  return (
    <div className={cx('relative z-(--layer-sticky) hidden shrink-0 gap-2 lg:flex', className)}>
      {arrow(-1, t('common.row.prev', { name }), atStart)}
      {arrow(1, t('common.row.next', { name }), atEnd)}
    </div>
  );
}
