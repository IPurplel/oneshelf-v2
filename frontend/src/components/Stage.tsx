import { type ReactNode, useLayoutEffect, useState } from 'react';
import { dominantCoverColour } from '../lib/coverTint';
import { cx } from '../lib/cx';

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
    const ground = document.querySelector('.os-stage');
    meta.content = ground ? getComputedStyle(ground).getPropertyValue('--color-stage').trim() : '';
    if (meta.content) document.head.append(meta);
    return () => {
      root.style.removeProperty('--stage-tint');
      meta.remove();
    };
  }, [tint, on]);
}

/** The colour a stage takes from its cover: pass `onImage` to the Cover, `tint` to the Stage. Remember to key by cover. */
export function useCoverColour(): { tint: string | null; onImage: (img: HTMLImageElement) => void } {
  const [tint, setTint] = useState<string | null>(null);
  return { tint, onImage: (img) => setTint(dominantCoverColour(img)) };
}

/** DESIGN §7 "Stage": the page's one work, full width on the colour of its cover. One per page, first thing on it. */
export function Stage({
  tint,
  children,
  className,
  labelledBy,
}: {
  tint: string | null;
  children: ReactNode;
  className?: string;
  labelledBy?: string;
}) {
  useStageGround(tint);
  return (
    <section aria-labelledby={labelledBy} className="os-stage">
      <div className={cx('mx-auto w-full max-w-(--page-max) px-4 md:px-5 lg:px-8', className)}>
        {children}
      </div>
    </section>
  );
}
