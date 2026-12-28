import type { ReactNode } from 'react';

/** Sign-in, sign-up, first run and change password ask one thing at a time: one quiet column, the question centred
 * over it (DESIGN S-7), no box around anything. */
export function AuthShell({
  title,
  note,
  children,
}: {
  title: ReactNode;
  /** muted words under the title */
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <main
      id="main"
      className="mx-auto flex min-h-dvh w-full max-w-105 flex-col justify-center gap-5 px-4 py-6"
    >
      <header className="flex flex-col gap-2 text-center">
        <h1 className="text-balance text-title-1 font-semibold">{title}</h1>
        {note ? <p className="text-body text-text-muted">{note}</p> : null}
      </header>
      {children}
    </main>
  );
}
