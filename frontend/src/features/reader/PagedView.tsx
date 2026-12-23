import { type PointerEvent, type ReactNode, useEffect, useRef, useState, type WheelEvent } from 'react';
import type { PageList } from '../../api/types';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import {
  dragIntent,
  dragOffset,
  type FitMode,
  type PagedDirection,
  releaseAction,
  swipeAction,
  tapAction,
  turnForDx,
} from './direction';
import { PageImage } from './PageImage';
import type { Spread } from './spreads';
import { TapZoneHint } from './TapZoneHint';

interface PagedViewProps {
  pages: PageList['pages'];
  /** 0-based; `pages.length` means the end-of-chapter card */
  index: number;
  /** the two facing pages to show together instead of `index` alone (fit = whole page only) */
  pairWith?: Spread | null;
  dir: PagedDirection;
  fit: FitMode;
  urlFor: (index: number) => string;
  /** the source's name, for a page it has removed */
  source: string;
  onSettled: (index: number, ok: boolean) => void;
  onRetry: (index: number) => void;
  onAction: (action: 'next' | 'prev' | 'chrome') => void;
  endCard: ReactNode;
  /** aspect to reserve when the server did not give one: the last known page's */
  fallbackAspect: number;
  onNatural: (index: number, aspect: number) => void;
  /** pointer drawing is on: swipes and taps must not turn the page */
  drawing?: boolean;
  /** annotation layer drawn over the displayed image (phase 5) */
  renderOverlay?: (index: number, aspect: number) => ReactNode;
}

const DOUBLE_TAP_MS = 300;
const DOUBLE_TAP_PX = 32;
const VELOCITY_WINDOW_MS = 100;
/** a pause this long ends one wheel gesture: a notch or a trackpad flick turns one page, not ten */
const WHEEL_QUIET_MS = 120;

interface Press {
  id: number;
  x: number;
  y: number;
  /** touch/pen presses may become a follow-the-finger drag; mouse keeps the release-only swipe */
  touch: boolean;
  mode: 'pending' | 'drag' | 'ignore';
  samples: { x: number; t: number }[];
}

/** One page at a time, or two facing pages (`pairWith`). Page turns are instant: no slide, no crossfade (DESIGN §6). */
export function PagedView({
  pages,
  index,
  pairWith = null,
  dir,
  fit,
  urlFor,
  source,
  onSettled,
  onRetry,
  onAction,
  endCard,
  fallbackAspect,
  onNatural,
  drawing = false,
  renderOverlay,
}: PagedViewProps) {
  const { t, formatNumber } = useT();
  const stage = useRef<HTMLDivElement>(null);
  const slide = useRef<HTMLDivElement>(null);
  const down = useRef<Press | null>(null);
  const swiped = useRef(false);
  const lastMiddle = useRef<{ t: number; x: number; y: number } | null>(null);
  const [zoom, setZoom] = useState<{ fx: number; fy: number } | null>(null);
  const [natural, setNatural] = useState<Readonly<Record<number, number>>>({});
  const lastWheel = useRef(0);
  const atEnd = index >= pages.length;
  const page = pages[index];
  const aspectOf = (i: number) => natural[i] ?? pages[i]?.aspect ?? fallbackAspect;
  const shownFirst = pairWith?.[0] ?? index;

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new page starts at the top, unzoomed
  useEffect(() => {
    setZoom(null);
    if (stage.current) stage.current.scrollTop = 0;
  }, [shownFirst]);

  useEffect(() => {
    const el = stage.current;
    if (!el || !zoom) return;
    el.scrollLeft = zoom.fx * el.scrollWidth - el.clientWidth / 2;
    el.scrollTop = zoom.fy * el.scrollHeight - el.clientHeight / 2;
  }, [zoom]);

  const pinchZoomed = () => (window.visualViewport?.scale ?? 1) > 1.01;

  const markSwiped = () => {
    swiped.current = true;
    setTimeout(() => {
      swiped.current = false;
    }, 300);
  };
  // On the end card `next` is let through: PagesReader opens the next chapter in place (DESIGN §11).
  const canTurnTo = (turn: 'next' | 'prev' | null) => (turn === 'prev' ? shownFirst > 0 : true);
  const stageWidth = () => stage.current?.getBoundingClientRect().width || window.innerWidth;
  const eligible = () => !drawing && !zoom && fit !== 'original' && !pinchZoomed();
  /** `spring`: animate back to rest; otherwise snap (a committed turn shows the new page instantly) */
  const rest = (spring: boolean) => {
    const el = slide.current;
    if (!el) return;
    el.classList.toggle('reader-spring', spring);
    el.style.transform = '';
  };

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (drawing) return;
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    const current = down.current;
    if (current && current.id !== event.pointerId) {
      // a second finger: this is a pinch, not a swipe
      if (current.mode === 'drag') rest(true);
      current.mode = 'ignore';
      return;
    }
    const touch = event.pointerType !== 'mouse';
    down.current = {
      id: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      touch,
      mode: 'pending',
      samples: [{ x: event.clientX, t: performance.now() }],
    };
  };

  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const press = down.current;
    if (!press?.touch || press.id !== event.pointerId || press.mode === 'ignore') return;
    const dx = event.clientX - press.x;
    const dy = event.clientY - press.y;
    if (press.mode === 'pending') {
      const intent = dragIntent(dx, dy);
      if (intent === 'pending') return;
      if (intent === 'vertical' || !eligible()) {
        press.mode = 'ignore';
        return;
      }
      press.mode = 'drag';
      slide.current?.classList.remove('reader-spring');
      try {
        event.currentTarget.setPointerCapture?.(event.pointerId);
      } catch {
        /* the pointer is already gone */
      }
    }
    const now = performance.now();
    press.samples.push({ x: event.clientX, t: now });
    while (press.samples.length > 2 && now - (press.samples[0]?.t ?? now) > VELOCITY_WINDOW_MS)
      press.samples.shift();
    const el = slide.current;
    if (el) {
      const offset = dragOffset(dx, stageWidth(), canTurnTo(turnForDx(dx, dir)));
      el.style.transform = `translateX(${offset}px)`;
    }
  };

  const onPointerCancel = (event: PointerEvent<HTMLDivElement>) => {
    const press = down.current;
    if (!press || press.id !== event.pointerId) return;
    down.current = null;
    if (press.mode === 'drag') rest(true);
  };

  const onPointerUp = (event: PointerEvent<HTMLDivElement>) => {
    const start = down.current;
    if (!start || start.id !== event.pointerId) return;
    down.current = null;
    if (start.mode === 'ignore' && start.touch) return;
    if (start.mode === 'drag') {
      const dx = event.clientX - start.x;
      const first = start.samples[0] ?? { x: start.x, t: 0 };
      const last = start.samples[start.samples.length - 1] ?? first;
      const span = last.t - first.t;
      const stale = performance.now() - last.t > VELOCITY_WINDOW_MS;
      const velocity = span > 0 && !stale ? (last.x - first.x) / span : 0;
      const turn = releaseAction(dx, velocity, stageWidth(), dir);
      markSwiped(); // a drag is never also a tap
      if (turn && canTurnTo(turn)) {
        rest(false);
        onAction(turn);
      } else {
        rest(true);
      }
      return;
    }
    if (zoom || fit === 'original' || pinchZoomed()) return;
    const action = swipeAction(event.clientX - start.x, event.clientY - start.y, dir);
    if (!action) return;
    markSwiped();
    onAction(action);
  };

  const onClick = (event: React.MouseEvent<HTMLDivElement>) => {
    if (drawing || swiped.current) return;
    if ((event.target as HTMLElement).closest('button, a, input, [role="dialog"]')) return;
    if (pinchZoomed()) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const width = rect.width || window.innerWidth;
    const action = tapAction((event.clientX - rect.left) / width, dir);
    if (action !== 'chrome') {
      if (!zoom) onAction(action);
      return;
    }
    const now = Date.now();
    const prev = lastMiddle.current;
    if (
      !atEnd &&
      prev &&
      now - prev.t < DOUBLE_TAP_MS &&
      Math.hypot(event.clientX - prev.x, event.clientY - prev.y) < DOUBLE_TAP_PX
    ) {
      lastMiddle.current = null;
      onAction('chrome'); // undo the first tap's toggle
      const box = stage.current?.getBoundingClientRect();
      setZoom((z) =>
        z || !box
          ? null
          : {
              fx: (event.clientX - box.left) / (box.width || 1),
              fy: (event.clientY - box.top) / (box.height || 1),
            },
      );
      return;
    }
    lastMiddle.current = { t: now, x: event.clientX, y: event.clientY };
    onAction('chrome');
  };

  // The wheel turns pages when there is nothing to scroll. It never leaves the chapter: that takes a click or key.
  const onWheel = (event: WheelEvent<HTMLDivElement>) => {
    const now = performance.now();
    const quiet = now - lastWheel.current > WHEEL_QUIET_MS;
    lastWheel.current = now;
    if (!quiet || event.ctrlKey || drawing || zoom || fit !== 'height' || pinchZoomed()) return;
    if (Math.abs(event.deltaY) <= Math.abs(event.deltaX) || event.deltaY === 0) return;
    const turn = event.deltaY > 0 ? 'next' : 'prev';
    if ((turn === 'next' && atEnd) || (turn === 'prev' && shownFirst <= 0)) return;
    onAction(turn);
  };

  const image = (i: number, options: { fill: boolean; aspect: number | null; className?: string }) => (
    <PageImage
      src={urlFor(i)}
      alt={t('reader.page.alt', { n: formatNumber(i + 1), total: formatNumber(pages.length) })}
      source={source}
      priority
      {...options}
      onSettled={(ok, size) => {
        if (size && size.height > 0) {
          const aspect = size.width / size.height;
          onNatural(i, aspect);
          setNatural((prev) => (prev[i] === aspect ? prev : { ...prev, [i]: aspect }));
        }
        onSettled(i, ok);
      }}
      onRetry={() => onRetry(i)}
    >
      {renderOverlay?.(i, aspectOf(i))}
    </PageImage>
  );

  const scrolls = fit !== 'height' || zoom !== null;
  return (
    <div className="relative size-full">
      {/* biome-ignore lint/a11y/useKeyWithClickEvents: every tap action has a keyboard and button equivalent (arrows, Space, chrome buttons; UX-A11Y-012) */}
      {/* biome-ignore lint/a11y/noStaticElementInteractions: the page surface is a gesture target; its actions are all available on real controls */}
      <div
        ref={stage}
        data-testid="paged-stage"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerCancel}
        onClick={onClick}
        onWheel={onWheel}
        className={cx(
          'flex size-full flex-col bg-reader-canvas',
          scrolls ? 'overflow-auto' : 'overflow-hidden',
          fit === 'original' || zoom ? 'reader-touch-free' : 'reader-touch-paged',
        )}
      >
        <div ref={slide} data-testid="paged-slide" className="flex size-full flex-col">
          {atEnd ? (
            endCard
          ) : pairWith ? (
            <div
              dir={dir}
              data-testid="paged-pair"
              className={cx('flex justify-center', !zoom && 'size-full')}
              style={zoom ? { inlineSize: '200%' } : undefined}
            >
              {pairWith.map((i) => (
                <div
                  key={pages[i]?.index ?? i}
                  className={zoom ? 'w-1/2' : 'h-full max-w-1/2'}
                  style={zoom ? undefined : { aspectRatio: String(aspectOf(i)) }}
                >
                  {image(i, { fill: !zoom, aspect: zoom ? aspectOf(i) : null })}
                </div>
              ))}
            </div>
          ) : page ? (
            <div
              key={page.index}
              className={cx(
                fit === 'height' && !zoom && 'size-full',
                fit === 'width' && !zoom && 'mx-auto my-auto w-full',
                fit === 'original' && !zoom && 'mx-auto my-auto w-max min-w-full',
              )}
              style={zoom ? { inlineSize: '200%' } : undefined}
            >
              {image(index, {
                fill: fit === 'height' && !zoom,
                aspect: fit === 'height' && !zoom ? null : (page.aspect ?? fallbackAspect),
                className: fit === 'original' && !zoom ? '[&>img]:size-auto [&>img]:max-w-none' : undefined,
              })}
            </div>
          ) : null}
        </div>
      </div>
      <TapZoneHint dir={dir} />
    </div>
  );
}
