import {
  type ReactNode,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
  useEffect,
  useId,
  useRef,
} from 'react';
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

const CLOSE_FRACTION = 0.3;
const FLICK_PX_PER_MS = 0.5;
const UP_RESISTANCE = 0.2;

interface Drag {
  startY: number;
  lastY: number;
  lastT: number;
  velocity: number;
  dy: number;
}

/** The native <dialog> with showModal(): focus containment and an inert background for free (DESIGN §12). */
export function DialogShell({
  open,
  onClose,
  title,
  description,
  children,
  initialFocus,
  className,
  sheet = false,
}: DialogProps & { className: string; sheet?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const titleId = useId();
  const descriptionId = useId();
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const initialFocusRef = useRef(initialFocus);
  initialFocusRef.current = initialFocus;

  const drag = useRef<Drag | null>(null);
  const moveTo = (value: string, transition: string) => {
    const dialog = ref.current;
    if (!dialog) return;
    dialog.style.transition = transition;
    dialog.style.transform = value;
  };
  const dragStart = (event: ReactPointerEvent<HTMLElement>, fromHeader: boolean) => {
    if (event.pointerType === 'mouse' || !event.isPrimary) return;
    // a header drag only counts while the sheet content is scrolled to the top
    if (fromHeader && (ref.current?.scrollTop ?? 0) > 0) return;
    const now = performance.now();
    drag.current = { startY: event.clientY, lastY: event.clientY, lastT: now, velocity: 0, dy: 0 };
    event.currentTarget.setPointerCapture?.(event.pointerId);
    moveTo('', 'none');
  };
  const dragMove = (event: ReactPointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d) return;
    const now = performance.now();
    const dt = now - d.lastT;
    if (dt > 0) d.velocity = (event.clientY - d.lastY) / dt;
    d.lastY = event.clientY;
    d.lastT = now;
    const raw = event.clientY - d.startY;
    d.dy = raw > 0 ? raw : raw * UP_RESISTANCE;
    moveTo(`translateY(${d.dy}px)`, 'none');
  };
  const dragEnd = (event: ReactPointerEvent<HTMLElement>, cancelled: boolean) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    const height = ref.current?.offsetHeight ?? 0;
    const close =
      !cancelled && (d.dy > height * CLOSE_FRACTION || (d.dy > 0 && d.velocity > FLICK_PX_PER_MS));
    moveTo('', close ? '' : 'transform var(--dur-moderate) var(--ease-expressive)');
    if (close) onCloseRef.current();
  };
  const dragProps = (fromHeader: boolean) => ({
    onPointerDown: (e: ReactPointerEvent<HTMLElement>) => dragStart(e, fromHeader),
    onPointerMove: dragMove,
    onPointerUp: (e: ReactPointerEvent<HTMLElement>) => dragEnd(e, false),
    onPointerCancel: (e: ReactPointerEvent<HTMLElement>) => dragEnd(e, true),
  });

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
          {sheet ? (
            <div
              data-sheet-grab
              aria-hidden="true"
              className="-mx-5 -mt-5 -mb-3 flex h-11 touch-none items-center justify-center lg:hidden"
              {...dragProps(false)}
            >
              <span className="h-1 w-9 rounded-round bg-border-strong" />
            </div>
          ) : null}
          <div
            className={cx('flex flex-col gap-4', sheet && 'touch-none lg:touch-auto')}
            {...(sheet ? dragProps(true) : {})}
          >
            <h2 id={titleId} className="text-title-3 font-semibold">
              {title}
            </h2>
            {description ? (
              <p id={descriptionId} className="-mt-2 text-small text-text-muted">
                {description}
              </p>
            ) : null}
          </div>
          {children}
        </div>
      ) : null}
    </dialog>
  );
}
