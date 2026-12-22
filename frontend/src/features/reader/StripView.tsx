import {
  type ReactNode,
  type RefObject,
  useEffect,
  useLayoutEffect,
  useReducer,
  useRef,
  useState,
} from 'react';
import type { PageList } from '../../api/types';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { type PagedDirection, tapAction } from './direction';
import { PageImage } from './PageImage';

export const STRIP_BEFORE = 3;
export const STRIP_AFTER = 6;
const DEFAULT_ASPECT = 2 / 3;

interface StripViewProps {
  pages: PageList['pages'];
  startIndex: number;
  scrollRef: RefObject<HTMLDivElement | null>;
  urlFor: (index: number) => string;
  isLoaded: (index: number) => boolean;
  onSettled: (index: number, ok: boolean) => void;
  onRetry: (index: number) => void;
  onIndex: (index: number) => void;
  onChromeTap: () => void;
  onReachEnd: () => void;
  endCard: ReactNode;
  measured: RefObject<Map<number, number>>;
  dir: PagedDirection;
  /** fit = width: a wider strip than the 720 px default */
  wide?: boolean;
  /** annotation layer drawn over each mounted page (phase 5) */
  renderOverlay?: (index: number, aspect: number) => ReactNode;
}

/**
 * Continuous strip: pages stacked with no gap, width capped at 720 px (1120 px with fit = width), only a window of pages mounted
 * (3 before, 6 after, PERF-FRONTEND-013) with height placeholders so nothing jumps (PERF-FRONTEND-004).
 */
export function StripView({
  pages,
  startIndex,
  scrollRef,
  urlFor,
  isLoaded,
  onSettled,
  onRetry,
  onIndex,
  onChromeTap,
  onReachEnd,
  endCard,
  measured,
  dir,
  wide = false,
  renderOverlay,
}: StripViewProps) {
  const { t, formatNumber } = useT();
  const [center, setCenter] = useState(startIndex);
  const [visible, setVisible] = useState<number[]>([startIndex]);
  const [, bump] = useReducer((n: number) => n + 1, 0);
  const endRef = useRef<HTMLDivElement>(null);
  const raf = useRef(0);
  const centerRef = useRef(center);
  centerRef.current = center;

  const aspectOf = (i: number): number => measured.current?.get(i) ?? pages[i]?.aspect ?? DEFAULT_ASPECT;
  const from = Math.max(0, center - STRIP_BEFORE);
  const to = Math.min(pages.length - 1, center + STRIP_AFTER);
  const ratio = (a: number, b: number): number => {
    let sum = 0;
    for (let i = a; i < b; i++) sum += 1 / aspectOf(i);
    return sum;
  };
  const above = ratio(0, from);
  const below = ratio(to + 1, pages.length);

  // Open at the saved page: it is inside the mounted window, so it can be scrolled into view at once.
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs once on mount
  useLayoutEffect(() => {
    if (startIndex > 0)
      scrollRef.current
        ?.querySelector(`[data-strip-index="${startIndex}"]`)
        ?.scrollIntoView({ block: 'start' });
  }, []);

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;
    const measure = () => {
      raf.current = 0;
      const box = container.getBoundingClientRect();
      const line = box.top + box.height * 0.33;
      let current = -1;
      const seen: number[] = [];
      for (const el of container.querySelectorAll<HTMLElement>('[data-strip-index]')) {
        const r = el.getBoundingClientRect();
        const i = Number(el.dataset.stripIndex);
        if (r.bottom > box.top && r.top < box.bottom) seen.push(i);
        if (current < 0 && r.top <= line && r.bottom > line) current = i;
      }
      setVisible((prev) => (prev.join() === seen.join() ? prev : seen));
      if (current >= 0 && current !== centerRef.current) {
        setCenter(current);
        onIndex(current);
      }
    };
    const onScroll = () => {
      if (!raf.current) raf.current = requestAnimationFrame(measure);
    };
    container.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      container.removeEventListener('scroll', onScroll);
      if (raf.current) cancelAnimationFrame(raf.current);
    };
  }, [scrollRef, onIndex]);

  useEffect(() => {
    const el = endRef.current;
    if (!el) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) onReachEnd();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [onReachEnd]);

  const shown = new Set(visible);
  shown.add(center);
  const items: ReactNode[] = [];
  for (let i = from; i <= to; i++) {
    const page = pages[i];
    if (!page) continue;
    const loaded = shown.has(i) || isLoaded(i);
    items.push(
      <div key={page.index} data-strip-index={i}>
        <PageImage
          src={loaded ? urlFor(i) : undefined}
          alt={t('reader.page.alt', { n: formatNumber(i + 1), total: formatNumber(pages.length) })}
          priority={i === center}
          aspect={aspectOf(i)}
          onSettled={(ok, natural) => {
            if (natural && natural.height > 0) {
              const value = natural.width / natural.height;
              if (Math.abs((measured.current?.get(i) ?? 0) - value) > 0.001) {
                measured.current?.set(i, value);
                bump();
              }
            }
            onSettled(i, ok);
          }}
          onRetry={() => onRetry(i)}
        >
          {renderOverlay?.(i, aspectOf(i))}
        </PageImage>
      </div>,
    );
  }

  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: chrome has the `m` key and the visible-on-focus show button
    // biome-ignore lint/a11y/noStaticElementInteractions: scroll surface; a middle tap only toggles the chrome
    <div
      ref={scrollRef}
      dir={dir}
      className="reader-touch-free size-full overflow-y-auto overflow-x-hidden bg-reader-canvas"
      onClick={(event) => {
        if ((event.target as HTMLElement).closest('button, a, input')) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (tapAction((event.clientX - rect.left) / (rect.width || window.innerWidth), 'ltr') === 'chrome')
          onChromeTap();
      }}
    >
      <div className={cx('mx-auto w-full', wide ? 'max-w-280' : 'max-w-180')}>
        {above > 0 ? <div aria-hidden="true" style={{ aspectRatio: String(1 / above) }} /> : null}
        {items}
        {below > 0 ? <div aria-hidden="true" style={{ aspectRatio: String(1 / below) }} /> : null}
      </div>
      <div ref={endRef} className="min-h-dvh">
        {to === pages.length - 1 ? endCard : null}
      </div>
    </div>
  );
}
