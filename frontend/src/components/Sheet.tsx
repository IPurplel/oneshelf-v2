import { type DialogProps, DialogShell } from './DialogShell';

/** Same API as Dialog: a bottom sheet below the desktop breakpoint, a 360 px dialog from `lg` up. */
export function Sheet(props: DialogProps) {
  return (
    <DialogShell
      {...props}
      sheet
      className="os-sheet m-0 mt-auto w-full max-w-none rounded-t-sheet lg:m-auto lg:max-w-90 lg:rounded-sheet"
    />
  );
}
