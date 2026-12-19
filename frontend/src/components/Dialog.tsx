import { type DialogProps, DialogShell } from './DialogShell';

export type { DialogProps };

/** Centered modal, 360 px wide; fades in (DESIGN §6). */
export function Dialog(props: DialogProps) {
  return <DialogShell {...props} className="os-dialog m-auto w-full max-w-90 rounded-sheet" />;
}
