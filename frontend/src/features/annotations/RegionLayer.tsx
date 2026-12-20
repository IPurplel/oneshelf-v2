import { useRef, useState } from 'react';
import type { PageRegionAnchor } from '../../api/types';
import { cx } from '../../lib/cx';
import { type Point, type Region, regionFromDrag } from './anchors';

interface RegionLayerProps {
  regions: PageRegionAnchor[];
  /** width / height of the page image; the layer is exactly the displayed image */
  aspect: number;
  drawing: boolean;
  onDraw: (region: Region) => void;
}

/**
 * Highlighted regions as a 2 px outline in the reader's chrome accent, over the displayed page image
 * (never colour alone: the list names each one). While `drawing`, it also captures a pointer drag. The layer
 * fills the parent and centres a box with the page's own aspect, so fractions map onto the picture, not onto
 * the letterboxing. Page images are never mirrored (DESIGN S-12), so these insets are physical on purpose.
 */
export function RegionLayer({ regions, aspect, drawing, onDraw }: RegionLayerProps) {
  const box = useRef<HTMLDivElement>(null);
  const start = useRef<Point | null>(null);
  const [live, setLive] = useState<Region | null>(null);

  const finish = (a: Point, b: Point): Region | null => {
    const rect = box.current?.getBoundingClientRect();
    if (!rect) return null;
    return regionFromDrag({ left: rect.left, top: rect.top, width: rect.width, height: rect.height }, a, b);
  };

  return (
    <div
      aria-hidden={drawing ? undefined : true}
      className={cx(
        'absolute inset-0 flex items-center justify-center [container-type:size]',
        drawing ? 'z-10' : 'pointer-events-none',
      )}
    >
      <div
        ref={box}
        data-testid={drawing ? 'region-draw-layer' : undefined}
        style={{ width: `min(100cqw, calc(100cqh * ${aspect}))`, aspectRatio: String(aspect) }}
        className={cx('relative', drawing && 'cursor-crosshair touch-none')}
        onPointerDown={
          drawing
            ? (event) => {
                if (event.button !== 0) return;
                start.current = { x: event.clientX, y: event.clientY };
                event.currentTarget.setPointerCapture?.(event.pointerId);
              }
            : undefined
        }
        onPointerMove={
          drawing
            ? (event) => {
                if (start.current) setLive(finish(start.current, { x: event.clientX, y: event.clientY }));
              }
            : undefined
        }
        onPointerUp={
          drawing
            ? (event) => {
                const from = start.current;
                start.current = null;
                setLive(null);
                if (!from) return;
                const region = finish(from, { x: event.clientX, y: event.clientY });
                if (region) onDraw(region);
              }
            : undefined
        }
        onPointerCancel={
          drawing
            ? () => {
                start.current = null;
                setLive(null);
              }
            : undefined
        }
      >
        {[...regions.map((r) => ({ x: r.x, y: r.y, w: r.w, h: r.h, saved: true })), ...(live ? [{ ...live, saved: false }] : [])].map(
          (r, i) => (
            <div
              // biome-ignore lint/suspicious/noArrayIndexKey: regions of one page are positional and static
              key={i}
              data-region={r.saved ? '' : undefined}
              style={{
                inset: `${r.y * 100}% auto auto ${r.x * 100}%`,
                width: `${r.w * 100}%`,
                height: `${r.h * 100}%`,
              }}
              className={cx(
                'absolute outline-2 -outline-offset-1 outline-reader-chrome-accent',
                !r.saved && 'outline-dashed',
              )}
            />
          ),
        )}
      </div>
    </div>
  );
}
