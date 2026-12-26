import type { ReactNode } from 'react';
import { cx } from '../../lib/cx';

/** Sign-in, sign-up, first run and change password share one quiet column: the title stands on the shelf's board,
 * the form lies under it. No box around either. */
export function AuthShell({
  title,
  note,
  board = true,
  children,
}: {
  title: ReactNode;
  /** one muted line under the title */
  note?: ReactNode;
  /** off where the screen stands something on a board of its own */
  board?: boolean;
  children: ReactNode;
}) {
  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh w-full max-w-105 flex-col justify-center gap-6 px-4 py-7 lg:max-w-100"
    >
      <header className={cx('flex flex-col gap-1', board && 'border-b-(length:--plank-h) border-plank pb-3')}>
        <h1 className="text-balance text-title-1 font-semibold">{title}</h1>
        {note ? <p className="text-body text-text-muted">{note}</p> : null}
      </header>
      {children}
    </main>
  );
}
