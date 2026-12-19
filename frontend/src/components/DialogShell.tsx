import { type ReactNode, type RefObject, useEffect, useId, useRef } from 'react';
import { cx } from '../lib/cx';
import './components.css';

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children?: ReactNode;
  /** element to focus on open; default is the first focusable control */
  initialFocus?: RefObject<HTMLElement | null>;
}

const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** The native <dialog> with showModal(): focus containment and an inert background for free (DESIGN §12). */
export function DialogShell({
  open,
  onClose,
  title,
  description,
  children,
  initialFocus,
  className,
}: DialogProps & { className: string }) {
  const ref = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const titleId = useId();
  const descriptionId = useId();
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const initialFocusRef = useRef(initialFocus);
  initialFocusRef.current = initialFocus;

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open) {
      opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      if (!dialog.open) dialog.showModal();
      const target =
        initialFocusRef.current?.current ?? dialog.querySelector<HTMLElement>(FOCUSABLE) ?? dialog;
      target.focus();
      return;
    }
    if (dialog.open) dialog.close();
    opener.current?.focus();
    opener.current = null;
  }, [open]);

  useEffect(
    () => () => {
      ref.current?.open && ref.current.close();
      opener.current?.focus();
    },
    [],
  );

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-describedby={description ? descriptionId : undefined}
      tabIndex={-1}
      className={cx('border-0 bg-surface p-0 text-text shadow-overlay backdrop:bg-scrim', className)}
      onCancel={(event) => {
        event.preventDefault();
        onCloseRef.current();
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          event.preventDefault();
          onCloseRef.current();
        }
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onCloseRef.current();
      }}
    >
      {open ? (
        <div className="flex flex-col gap-4 p-5 pb-[max(var(--space-5),env(safe-area-inset-bottom))]">
          <h2 id={titleId} className="text-title-3 font-semibold">
            {title}
          </h2>
          {description ? (
            <p id={descriptionId} className="-mt-2 text-small text-text-muted">
              {description}
            </p>
          ) : null}
          {children}
        </div>
      ) : null}
    </dialog>
  );
}
