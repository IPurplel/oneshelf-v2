import { X } from 'lucide-react';
import {
  type ReactNode,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
  useEffect,
  useId,
  useRef,
} from 'react';
import { createPortal } from 'react-dom';
import { useT } from '../i18n';
import { cx } from '../lib/cx';
import { IconButton } from './IconButton';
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

const FLICK_WINDOW_MS = 100;
const DESKTOP_QUERY = '(min-width: 64rem)';

interface Drag {
  startY: number;
  samples: { y: number; t: number }[];
  dy: number;
}

/** Speed (px/ms) over the last FLICK_WINDOW_MS only; a pause before lifting means no flick. */
function recentVelocity(samples: Drag['samples'], now: number): number {
  const recent = samples.filter((s) => now - s.t <= FLICK_WINDOW_MS);
  const first = recent[0];
  const last = recent[recent.length - 1];
  if (!first || !last || last.t <= first.t) return 0;
  return (last.y - first.y) / (last.t - first.t);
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
  const { t } = useT();
  const ref = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const titleId = useId();
  const descriptionId = useId();
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const initialFocusRef = useRef(initialFocus);
  initialFocusRef.current = initialFocus;

  const drag = useRef<Drag | null>(null);
  // a press that starts inside and ends on the backdrop (selecting text) must not discard the input
  const pressedBackdrop = useRef(false);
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
    // at lg and up the sheet is a centred dialog and the grab handle is hidden: no drag at all
    if (fromHeader && window.matchMedia?.(DESKTOP_QUERY).matches) return;
    drag.current = { startY: event.clientY, samples: [{ y: event.clientY, t: performance.now() }], dy: 0 };
    event.currentTarget.setPointerCapture?.(event.pointerId);
    moveTo('', 'none');
  };
  const dragMove = (event: ReactPointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d) return;
    const now = performance.now();
    d.samples = [...d.samples.filter((s) => now - s.t <= FLICK_WINDOW_MS), { y: event.clientY, t: now }];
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
    const velocity = recentVelocity(d.samples, performance.now());
    const close = !cancelled && (d.dy > height * CLOSE_FRACTION || (d.dy > 0 && velocity > FLICK_PX_PER_MS));
    // on close keep the dragged position until the dialog is gone (cleared when it opens again)
    if (close) moveTo(`translateY(${d.dy}px)`, 'none');
    else moveTo('', 'transform var(--dur-moderate) var(--ease-expressive)');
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
      dialog.style.transform = '';
      dialog.style.transition = '';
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

  // in the body, so one opened from a stage keeps the page's own colours
  return createPortal(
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
      onPointerDown={(event) => {
        pressedBackdrop.current = event.target === event.currentTarget;
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget && pressedBackdrop.current) onCloseRef.current();
        pressedBackdrop.current = false;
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
            <div className="flex items-center justify-between gap-2">
              <h2 id={titleId} className="text-title-3 font-semibold">
                {title}
              </h2>
              {sheet ? (
                <IconButton
                  label={t('common.close')}
                  icon={X}
                  className="-me-2 shrink-0 lg:hidden"
                  onClick={() => onCloseRef.current()}
                />
              ) : null}
            </div>
            {description ? (
              <p id={descriptionId} className="-mt-2 text-small text-text-muted">
                {description}
              </p>
            ) : null}
          </div>
          {children}
        </div>
      ) : null}
    </dialog>,
    document.body,
  );
}
