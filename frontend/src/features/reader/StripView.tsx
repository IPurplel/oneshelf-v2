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
  /** how far down the start page to open (0..1) */
  startOffset?: number;
  scrollRef: RefObject<HTMLDivElement | null>;
  urlFor: (index: number) => string;
  /** the source's name, for a page it has removed */
  source: string;
  isLoaded: (index: number) => boolean;
  onSettled: (index: number, ok: boolean) => void;
  onRetry: (index: number) => void;
  onIndex: (index: number) => void;
  /** the reader scrolled: how far down page `index` the screen starts; null when the page fits on the screen */
  onOffset: (index: number, offset: number | null) => void;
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
  startOffset = 0,
  scrollRef,
  urlFor,
  source,
  isLoaded,
  onSettled,
  onRetry,
  onIndex,
  onOffset,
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
  // Heights are guesses until the pictures load, so the place is set again after each one until the reader scrolls.
  const touched = useRef(false);
  const toStart = () => {
    const box = scrollRef.current;
    const el = box?.querySelector(`[data-strip-index="${startIndex}"]`);
    if (!box || !el) return;
    el.scrollIntoView({ block: 'start' });
    if (startOffset > 0) box.scrollTop += el.getBoundingClientRect().height * startOffset;
  };
  useLayoutEffect(() => {
    if (!touched.current && (startIndex > 0 || startOffset > 0)) toStart();
  });

  // Only a scroll the reader made is a new position; the ones above (and layout shifts) are not.
  useEffect(() => {
    const box = scrollRef.current;
    if (!box) return;
    const touch = () => {
      touched.current = true;
    };
    const kinds = ['wheel', 'touchstart', 'pointerdown', 'mousedown'] as const;
    for (const kind of kinds) box.addEventListener(kind, touch, { passive: true });
    window.addEventListener('keydown', touch);
    return () => {
      for (const kind of kinds) box.removeEventListener(kind, touch);
      window.removeEventListener('keydown', touch);
    };
  }, [scrollRef]);

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;
    const measure = () => {
      raf.current = 0;
      const box = container.getBoundingClientRect();
      const line = box.top + box.height * 0.33;
      let current = -1;
      let offset: number | null = null;
      const seen: number[] = [];
      for (const el of container.querySelectorAll<HTMLElement>('[data-strip-index]')) {
        const r = el.getBoundingClientRect();
        const i = Number(el.dataset.stripIndex);
        if (r.bottom > box.top && r.top < box.bottom) seen.push(i);
        if (current < 0 && r.top <= line && r.bottom > line) {
          current = i;
          if (r.height > box.height)
            offset = Math.round(Math.max(0, (box.top - r.top) / r.height) * 10_000) / 10_000;
        }
      }
      setVisible((prev) => (prev.join() === seen.join() ? prev : seen));
      if (current >= 0 && current !== centerRef.current) {
        setCenter(current);
        onIndex(current);
      }
      if (current >= 0 && touched.current) onOffset(current, offset);
    };
    const onScroll = () => {
      if (!raf.current) raf.current = requestAnimationFrame(measure);
    };
    container.addEventListener('scroll', onScroll, { passive: true });
    return () => {
      container.removeEventListener('scroll', onScroll);
      if (raf.current) cancelAnimationFrame(raf.current);
    };
  }, [scrollRef, onIndex, onOffset]);

  // Until the last page has its real height the end may sit on the screen by mistake: that is not a finished chapter.
  const lastIndex = pages.length - 1;
  const [lastReady, setLastReady] = useState(() => measured.current?.has(lastIndex) ?? false);
  useEffect(() => {
    const el = endRef.current;
    if (!el || !lastReady) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) onReachEnd();
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [onReachEnd, lastReady]);

  const shown = new Set(visible);
  shown.add(center);
  const items: ReactNode[] = [];
  for (let i = from; i <= to; i++) {
    const page = pages[i];
    if (!page) continue;
    const loaded = shown.has(i) || isLoaded(i);
    items.push(
      // a page's height is rarely a whole number of screen pixels: 1 px of overlap hides the dark hairline between two
      <div key={page.index} data-strip-index={i} className="-mb-px">
        <PageImage
          src={loaded ? urlFor(i) : undefined}
          alt={t('reader.page.alt', { n: formatNumber(i + 1), total: formatNumber(pages.length) })}
          source={source}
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
            if (i === lastIndex) setLastReady(true);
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
