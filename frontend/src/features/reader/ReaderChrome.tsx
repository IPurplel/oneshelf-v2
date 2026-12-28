import { ChevronLeft } from 'lucide-react';
import { type ReactNode, useId } from 'react';
import { Link } from 'react-router';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';

interface BarProps {
  visible: boolean;
  children: ReactNode;
  className?: string;
  /** keeps the chrome up while the pointer or focus is inside */
  onActivity?: () => void;
}

const BAR =
  'reader-chrome absolute inset-x-0 z-(--layer-reader-chrome) bg-reader-chrome-bg text-reader-chrome-text';

/** Solid ink: book text never shows through. Hidden chrome is inert, so it cannot take focus. */
export function TopBar({ visible, children, className, onActivity }: BarProps) {
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: pointer/focus activity only restarts the auto-hide timer
    <header
      data-visible={visible}
      inert={!visible}
      onPointerMove={onActivity}
      onFocus={onActivity}
      className={cx(BAR, 'reader-top top-0', className)}
    >
      {/* on a desktop the way back and the window's buttons sit in its corners */}
      <div className="mx-auto flex min-h-13 w-full max-w-180 items-center justify-between gap-1 pointer-coarse:min-h-14 pointer-coarse:sm:min-h-16 lg:max-w-none">
        {children}
      </div>
    </header>
  );
}

export function BottomBar({ visible, children, className, onActivity }: BarProps) {
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: pointer/focus activity only restarts the auto-hide timer
    <footer
      data-visible={visible}
      inert={!visible}
      onPointerMove={onActivity}
      onFocus={onActivity}
      className={cx(BAR, 'reader-bottom bottom-0', className)}
    >
      <div className="mx-auto flex w-full max-w-180 flex-col pt-1 lg:max-w-240">{children}</div>
    </footer>
  );
}

/**
 * The place, the first thing in the bottom bar: the step back, where the reader is in words, the reading line and the step
 * on. It runs the work's way. On a phone the line has its own row under the other three; on a desktop all four share one.
 */
export function PlaceRow({
  dir,
  prev,
  words,
  line,
  next,
}: {
  dir: 'rtl' | 'ltr';
  prev: ReactNode;
  words: ReactNode;
  line: ReactNode;
  next: ReactNode;
}) {
  return (
    <div
      dir={dir}
      className="grid grid-cols-[1fr_auto_1fr] items-center gap-x-2 [grid-template-areas:'prev_words_next''line_line_line'] max-[22rem]:[grid-template-areas:'words_words_words''prev_prev_next''line_line_line'] lg:grid-cols-[auto_auto_minmax(0,1fr)_auto] lg:gap-x-4 lg:[grid-template-areas:'prev_words_line_next']"
    >
      <div className="justify-self-start [grid-area:prev]">{prev}</div>
      <p className="text-center text-small tabular-nums [grid-area:words] lg:min-w-32">{words}</p>
      <div className="min-w-0 px-2 [grid-area:line]">{line}</div>
      <div className="justify-self-end [grid-area:next]">{next}</div>
    </div>
  );
}

/** The bottom bar's tools: they share the row on a phone and stand together on a desktop. */
export function ToolRow({ dir, children }: { dir: 'rtl' | 'ltr'; children: ReactNode }) {
  return (
    <div dir={dir} className="flex items-stretch gap-1 pb-1 lg:justify-center">
      {children}
    </div>
  );
}

/** The way back, named by where it goes: the work's title, with the chapter under it. One wide target. */
export function BackToWork({ to, title, chapter }: { to: string; title: string; chapter?: string[] }) {
  const { t } = useT();
  const chapterId = useId();
  const name = t('reader.back.to', { title });
  const facts = chapter ?? [];
  return (
    <Link
      to={to}
      aria-label={name}
      aria-describedby={facts.length > 0 ? chapterId : undefined}
      title={t('reader.back')}
      className="os-press flex min-h-12 min-w-0 flex-1 items-center gap-3 rounded-control pe-2 text-reader-chrome-text no-underline focus-visible:-outline-offset-2 hover:bg-reader-chrome-muted/25 lg:flex-initial lg:pe-4"
    >
      <ChevronLeft
        aria-hidden="true"
        size={24}
        strokeWidth={1.75}
        className="ms-2 shrink-0 rtl:-scale-x-100"
      />
      <span className="flex min-w-0 flex-col">
        <span dir="auto" className="os-title line-clamp-1 text-body font-medium">
          {title}
        </span>
        {facts.length > 0 ? (
          <span id={chapterId} className="flex min-w-0 gap-x-3 text-small text-reader-chrome-muted">
            {/* the number stays whole; the chapter's own title takes the cut */}
            {facts.map((fact, i) => (
              <span
                // biome-ignore lint/suspicious/noArrayIndexKey: a number and a title, in that order
                key={i}
                dir="auto"
                className={cx('os-title truncate', i < facts.length - 1 && 'shrink-0')}
              >
                {fact}{' '}
              </span>
            ))}
          </span>
        ) : null}
      </span>
    </Link>
  );
}
