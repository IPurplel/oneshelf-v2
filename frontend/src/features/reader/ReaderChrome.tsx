import type { ReactNode } from 'react';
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
      <div className="flex h-13 items-center gap-1 pointer-coarse:h-14 pointer-coarse:sm:h-16">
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
      <div className="flex min-h-13 items-center gap-1 pointer-coarse:min-h-14 pointer-coarse:sm:min-h-16">
        {children}
      </div>
    </footer>
  );
}
