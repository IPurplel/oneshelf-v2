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
  'reader-chrome absolute inset-x-0 z-(--layer-reader-chrome) bg-reader-chrome-bg/94 text-reader-chrome-text';

/** Solid ink at 94 % opacity, no blur (DESIGN S-2). Hidden chrome is inert, so it cannot take focus. */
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
      <div className="mx-auto flex min-h-13 w-full max-w-180 items-center gap-1 pointer-coarse:min-h-14 pointer-coarse:sm:min-h-16">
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
      <div className="mx-auto flex w-full max-w-180 flex-col">{children}</div>
    </footer>
  );
}

/** The way back, named by where it goes: the work's title, with the chapter under it. One wide target. */
export function BackToWork({ to, title, chapter }: { to: string; title: string; chapter?: string }) {
  const { t } = useT();
  const chapterId = useId();
  const name = t('reader.back.to', { title });
  return (
    <Link
      to={to}
      aria-label={name}
      aria-describedby={chapter ? chapterId : undefined}
      title={t('reader.back')}
      className="flex min-h-12 min-w-0 flex-1 items-center gap-2 rounded-control pe-2 text-reader-chrome-text no-underline hover:bg-reader-chrome-muted/25"
    >
      <ChevronLeft
        aria-hidden="true"
        size={24}
        strokeWidth={1.75}
        className="ms-2 shrink-0 rtl:-scale-x-100"
      />
      <span className="flex min-w-0 flex-col">
        <span dir="auto" className="os-title line-clamp-1 font-read text-body font-medium">
          {title}
        </span>
        {chapter ? (
          <span id={chapterId} dir="auto" className="os-title truncate text-small text-reader-chrome-muted">
            {chapter}
          </span>
        ) : null}
      </span>
    </Link>
  );
}
