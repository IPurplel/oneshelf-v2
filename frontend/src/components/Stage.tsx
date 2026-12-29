import { type ReactNode, useLayoutEffect, useState } from 'react';
import { dominantCoverColour } from '../lib/coverTint';
import { cx } from '../lib/cx';
import { PlaceLine } from './PlaceLine';

/** The colour as a plain hex value: the browser's own bar may not read a colour that is worked out from another one. */
function plainColour(colour: string): string {
  const canvas = document.createElement('canvas');
  canvas.width = 1;
  canvas.height = 1;
  const ctx = canvas.getContext?.('2d');
  if (!ctx) return colour;
  ctx.fillStyle = colour;
  ctx.fillRect(0, 0, 1, 1);
  const parts = [...ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)];
  return `#${parts.map((n) => n.toString(16).padStart(2, '0')).join('')}`;
}

/**
 * Gives the whole window the stage's colours while `on`: <html data-stage>, --stage-tint, and the phone browser's own bar
 * (theme-color). life.css turns the tint into a ground of fixed lightness, so text stays readable on every cover.
 */
export function useStageGround(tint: string | null, on = true): void {
  useLayoutEffect(() => {
    if (!on) return;
    const root = document.documentElement;
    root.setAttribute('data-stage', '');
    return () => root.removeAttribute('data-stage');
  }, [on]);
  useLayoutEffect(() => {
    if (!on) return;
    const root = document.documentElement;
    if (tint) root.style.setProperty('--stage-tint', tint);
    const meta = document.createElement('meta');
    meta.name = 'theme-color';
    const paint = () => {
      const ground = document.querySelector('.os-stage');
      const colour = ground ? getComputedStyle(ground).getPropertyValue('--color-stage').trim() : '';
      meta.content = colour ? plainColour(colour) : '';
      if (meta.content) document.head.append(meta);
    };
    paint();
    // the ground is darker in the dark theme: follow a change of theme while the page is open
    const themed = new MutationObserver(paint);
    themed.observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    const system = window.matchMedia?.('(prefers-color-scheme: dark)');
    system?.addEventListener?.('change', paint);
    return () => {
      themed.disconnect();
      system?.removeEventListener?.('change', paint);
      root.style.removeProperty('--stage-tint');
      meta.remove();
    };
  }, [tint, on]);
}

/** The colour a stage takes from its cover: pass `onImage` to the Cover, `tint` to the Stage. Another cover starts without one. */
export function useCoverColour(coverId: string | null): {
  tint: string | null;
  onImage: (img: HTMLImageElement) => void;
} {
  const [seen, setSeen] = useState<{ coverId: string; tint: string | null } | null>(null);
  return {
    tint: seen && seen.coverId === coverId ? seen.tint : null,
    onImage: (img) => {
      if (coverId) setSeen({ coverId, tint: dominantCoverColour(img) });
    },
  };
}

/** DESIGN §7 "Stage": the page's one work, full width on the colour of its cover. One per page, first thing on it. With
 * `place` its lower edge is the book's reading line, and the ribbon hangs from it into the page. */
export function Stage({
  tint,
  children,
  className,
  labelledBy,
  place,
}: {
  tint: string | null;
  children: ReactNode;
  className?: string;
  labelledBy?: string;
  /** how far the work is read, 0..1; null when it is not begun */
  place?: { value: number | null; label: string };
}) {
  useStageGround(tint);
  return (
    <div>
      <section aria-labelledby={labelledBy} className="os-stage">
        <div className={cx('mx-auto w-full max-w-(--page-max) px-4 md:px-5 lg:px-8', className)}>
          {children}
        </div>
      </section>
      {place?.value ? (
        <PlaceLine
          value={place.value}
          label={place.label}
          className="pointer-events-none z-(--layer-sticky)"
        />
      ) : null}
    </div>
  );
}
