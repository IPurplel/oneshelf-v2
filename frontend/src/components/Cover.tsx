import { useEffect, useState } from 'react';
import { coverUrl } from '../api/client';
import { cx } from '../lib/cx';

export type CoverSize = 'sm' | 'md' | 'lg';
interface CoverProps {
  coverId: string | null;
  title: string;
  /** sm 56 px (lists), md 112 px (work header), lg fills its parent (grids, the desktop work column) */
  size: CoverSize;
  className?: string;
  /** hover/press life (life.css): the cover rises a little under a pointer */
  lift?: boolean;
  /** CSS view-transition-name, set only on the cover being opened so it can travel to the next screen */
  transitionName?: string;
  /** on screen as soon as it is drawn: asked for at once, not when the browser finds it in view. Never at a high priority: the
   * request of a tap would wait behind it (P-6) */
  first?: boolean;
  /** not yet: the empty box of a picture that is still loading, and nothing asked for */
  later?: boolean;
  /** the loaded picture, e.g. to read its colour */
  onImage?: (image: HTMLImageElement) => void;
}

const WIDTH: Record<CoverSize, string> = { sm: 'w-14', md: 'w-28', lg: 'w-full' };
/** Hyphenation needs a language, and the work's is not known here; silent for screen readers (aria-hidden). */
const LATIN = /^[^\u0600-\u06ff]*$/;

/** The title standing in for a picture: centred in a small box, set large from the top of a tile like a printed cover. */
const STAND_IN: Record<CoverSize, string> = {
  sm: 'items-center justify-center p-1 text-center font-medium text-caption',
  md: 'items-center justify-center p-2 text-center font-medium text-small',
  // by the cover's own width, not the window's: a narrow one in a wide window is still narrow
  lg: 'items-start p-2 text-start font-semibold text-caption @min-[6rem]:p-3 @min-[6rem]:text-body @min-[10rem]:p-4 @min-[10rem]:text-title-3',
};
/** A long word would break in the middle at the usual size: the title is set one size down, or two. */
const STAND_IN_LONG =
  'items-start p-2 text-start font-semibold text-caption @min-[6rem]:text-small @min-[8rem]:text-body @min-[10rem]:p-4 @min-[10rem]:text-lead';
const STAND_IN_LONGER =
  'items-start p-2 text-start font-semibold text-caption @min-[8rem]:text-small @min-[10rem]:p-4 @min-[10rem]:text-body';
function standInLook(size: CoverSize, title: string): string {
  if (size !== 'lg') return STAND_IN[size];
  const longest = Math.max(...title.split(/[\s\-–/]+/).map((word) => word.length));
  return longest > 8 ? STAND_IN_LONGER : longest > 7 ? STAND_IN_LONG : STAND_IN.lg;
}
/** As many whole lines as the box holds, so the last one is never cut through the middle. */
const STAND_IN_LINES: Record<CoverSize, string> = {
  sm: 'line-clamp-3',
  md: 'line-clamp-5',
  lg: 'line-clamp-3 @min-[6rem]:line-clamp-4 @min-[8rem]:line-clamp-5',
};

/**
 * The server answers a cover it does not have yet with an empty 202 after a moment instead of holding one of the
 * browser's six connections (ARCHITECTURE §8.4a), so an <img> error may only mean "not yet". Ask again after these
 * waits (ms); meanwhile, and for good after the last one, the title stands in.
 */
const RETRY_AFTER = [400, 700, 1000, 1500, 2500, 4000, 6000, 10_000];
/**
 * The first waits of a cover on a phone's screen: these are few, and the server itself waits a moment before it says "not
 * yet". A wider window shows more covers than the browser has connections: asking soon for the first ones again would keep
 * the others from being asked for at all.
 */
const RETRY_IN_SIGHT = [100, 100];
const isPhone = () => window.innerWidth < 640;

/** Always a 2:3 box so nothing jumps. A missing image draws the title in the title face (DESIGN §13), not an icon. */
export function Cover({
  coverId,
  title,
  size,
  className,
  lift,
  transitionName,
  first,
  later,
  onImage,
}: CoverProps) {
  const [attempt, setAttempt] = useState(0);
  const [waiting, setWaiting] = useState(false);
  const [loaded, setLoaded] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: another cover starts from scratch
  useEffect(() => {
    setAttempt(0);
    setWaiting(false);
    setLoaded(false);
  }, [coverId]);
  useEffect(() => {
    if (!waiting) return;
    const wait = (first && isPhone() ? RETRY_IN_SIGHT[attempt] : undefined) ?? RETRY_AFTER[attempt];
    if (wait === undefined) return;
    const id = setTimeout(() => {
      setAttempt(attempt + 1);
      setWaiting(false);
    }, wait);
    return () => clearTimeout(id);
  }, [waiting, attempt, first]);
  const box = cx(
    'aspect-[2/3] shrink-0 overflow-hidden rounded-cover border border-border',
    WIDTH[size],
    lift && 'os-lift os-press',
    className,
  );
  const style = transitionName ? { viewTransitionName: transitionName } : undefined;
  const look = standInLook(size, title);
  // it grows (not w-full): an Arabic title in an English page takes back the room base.css keeps for its "…"
  const standIn = (
    <span
      dir="auto"
      lang={LATIN.test(title) ? 'en' : undefined}
      aria-hidden="true"
      className={cx('os-title min-w-0 flex-1', STAND_IN_LINES[size])}
    >
      {title}
    </span>
  );
  if (!coverId || waiting) {
    return (
      <div
        role="img"
        aria-label={title}
        style={style}
        className={cx(box, '@container bg-fill font-title text-text')}
      >
        <div className={cx('flex size-full', look)}>{standIn}</div>
      </div>
    );
  }
  if (later) return <div style={style} className={cx(box, 'bg-surface-sunk')} />;
  const covering = attempt > 0 && !loaded; // asked again: the title stays until the picture is really there
  return (
    <div style={style} className={cx(box, '@container relative bg-surface-sunk')}>
      {covering ? (
        <div className={cx('absolute inset-0 flex bg-fill font-title text-text', look)}>{standIn}</div>
      ) : null}
      <img
        src={coverUrl(coverId)}
        alt={title}
        loading={first ? 'eager' : 'lazy'}
        decoding="async"
        draggable={false}
        onLoad={(event) => {
          setLoaded(true);
          onImage?.(event.currentTarget);
        }}
        onError={() => setWaiting(true)}
        className={cx('size-full object-cover', covering && 'opacity-0')}
      />
    </div>
  );
}
