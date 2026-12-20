import { type PointerEvent, type ReactNode, useEffect, useRef, useState } from 'react';
import type { PageList } from '../../api/types';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { type FitMode, type PagedDirection, swipeAction, tapAction } from './direction';
import { PageImage } from './PageImage';

interface PagedViewProps {
  pages: PageList['pages'];
  /** 0-based; `pages.length` means the end-of-chapter card */
  index: number;
  dir: PagedDirection;
  fit: FitMode;
  urlFor: (index: number) => string;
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

/** One page at a time. Page turns are instant: no slide, no crossfade (DESIGN §6). */
export function PagedView({
  pages,
  index,
  dir,
  fit,
  urlFor,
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
  const down = useRef<{ x: number; y: number } | null>(null);
  const swiped = useRef(false);
  const lastMiddle = useRef<{ t: number; x: number; y: number } | null>(null);
  const [zoom, setZoom] = useState<{ fx: number; fy: number } | null>(null);
  const [naturalAspect, setNaturalAspect] = useState<{ index: number; aspect: number } | null>(null);
  const atEnd = index >= pages.length;
  const page = pages[index];

  // biome-ignore lint/correctness/useExhaustiveDependencies: a new page starts at the top, unzoomed
  useEffect(() => {
    setZoom(null);
    if (stage.current) stage.current.scrollTop = 0;
  }, [index]);

  useEffect(() => {
    const el = stage.current;
    if (!el || !zoom) return;
    el.scrollLeft = zoom.fx * el.scrollWidth - el.clientWidth / 2;
    el.scrollTop = zoom.fy * el.scrollHeight - el.clientHeight / 2;
  }, [zoom]);

  const pinchZoomed = () => (window.visualViewport?.scale ?? 1) > 1.01;

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (drawing) return;
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    down.current = { x: event.clientX, y: event.clientY };
  };
  const onPointerUp = (event: PointerEvent<HTMLDivElement>) => {
    const start = down.current;
    down.current = null;
    if (!start || zoom || fit === 'original' || pinchZoomed()) return;
    const action = swipeAction(event.clientX - start.x, event.clientY - start.y, dir);
    if (!action) return;
    swiped.current = true;
    setTimeout(() => {
      swiped.current = false;
    }, 300);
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

  const scrolls = fit !== 'height' || zoom !== null;
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents: every tap action has a keyboard and button equivalent (arrows, Space, chrome buttons; UX-A11Y-012)
    // biome-ignore lint/a11y/noStaticElementInteractions: the page surface is a gesture target; its actions are all available on real controls
    <div
      ref={stage}
      onPointerDown={onPointerDown}
      onPointerUp={onPointerUp}
      onClick={onClick}
      className={cx(
        'flex size-full flex-col bg-reader-canvas',
        scrolls ? 'overflow-auto' : 'overflow-hidden',
        fit === 'original' || zoom ? 'reader-touch-free' : 'reader-touch-paged',
      )}
    >
      {atEnd ? (
        endCard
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
          <PageImage
            src={urlFor(index)}
            alt={t('reader.page.alt', { n: formatNumber(index + 1), total: formatNumber(pages.length) })}
            priority
            fill={fit === 'height' && !zoom}
            aspect={fit === 'height' && !zoom ? null : (page.aspect ?? fallbackAspect)}
            className={fit === 'original' && !zoom ? '[&>img]:size-auto [&>img]:max-w-none' : undefined}
            onSettled={(ok, natural) => {
              if (natural && natural.height > 0) {
                onNatural(index, natural.width / natural.height);
                setNaturalAspect({ index, aspect: natural.width / natural.height });
              }
              onSettled(index, ok);
            }}
            onRetry={() => onRetry(index)}
          >
            {renderOverlay?.(
              index,
              naturalAspect?.index === index ? naturalAspect.aspect : (page.aspect ?? fallbackAspect),
            )}
          </PageImage>
        </div>
      ) : null}
    </div>
  );
}
