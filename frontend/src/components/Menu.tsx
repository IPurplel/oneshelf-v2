import { Check } from 'lucide-react';
import {
  type KeyboardEvent,
  type ReactNode,
  type Ref,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import { cx } from '../lib/cx';

export interface MenuItem {
  key: string;
  label: string;
  onSelect: () => void;
  danger?: boolean;
  /** Defined: the item is a `menuitemcheckbox` and selecting it keeps the menu open. */
  checked?: boolean;
}

/** Spread these onto the trigger button (a Button or an IconButton). */
export interface MenuTriggerProps {
  ref: Ref<HTMLButtonElement>;
  'aria-haspopup': 'menu';
  'aria-expanded': boolean;
  onClick: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => void;
}

interface MenuProps {
  /** Accessible name of the menu itself. */
  label?: string;
  /** one muted line over the items: what the choices below add up to now */
  note?: string;
  items: MenuItem[];
  trigger: (props: MenuTriggerProps) => ReactNode;
  /** Tailwind width class of the panel. */
  widthClass?: string;
  /** the side of the trigger the panel lines up with, where there is room for it */
  align?: 'start' | 'end';
}

/** The least space between the panel and the edge of the screen, and between it and its trigger. */
const EDGE = 8;
const GAP = 4;

/** Where the panel goes, in the window: under the trigger and lined up with one side of it, over it where the phone's bottom
 * bar or the end of the screen would cover it, on its other side where this one has no room, and never off the screen. */
function placePanel(button: HTMLElement, panel: HTMLElement, align: 'start' | 'end') {
  const at = button.getBoundingClientRect();
  const { width, height } = panel.getBoundingClientRect();
  const bar = document.querySelector('[data-bottom-bar]')?.getBoundingClientRect();
  const floor = bar && bar.height > 0 ? Math.min(window.innerHeight, bar.top) : window.innerHeight;
  const under = at.bottom + GAP;
  const over = at.top - GAP - height;
  const up = under + height > floor && over >= EDGE;
  const rtl = getComputedStyle(button).direction === 'rtl';
  const sides = [at.left, at.right - width];
  if ((align === 'end') !== rtl) sides.reverse();
  const last = document.documentElement.clientWidth - EDGE - width;
  const left = sides.find((x) => x >= EDGE && x <= last) ?? sides[0] ?? EDGE;
  return {
    x: Math.max(EDGE, Math.min(left, last)),
    origin: `${Math.round(at.left + at.width / 2 - Math.max(EDGE, Math.min(left, last)))}px ${up ? '100%' : '0'}`,
    y: up ? over : Math.max(EDGE, Math.min(under, floor - EDGE - height)),
  };
}

/**
 * WAI-ARIA menu button: ArrowUp/Down (wrapping), Home/End, Escape closes and returns focus, Tab closes,
 * an outside press closes. The panel is a popover: in the top layer, so no list, stage or bar clips or covers it. Opening focuses the first item; ArrowDown/ArrowUp on the trigger opens too.
 */
export function Menu({
  label,
  note,
  items,
  trigger,
  widthClass = 'w-56',
  align = 'end',
}: MenuProps): ReactNode {
  const [open, setOpen] = useState(false);
  const noteId = useId();
  const root = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const entries = useCallback(
    () => Array.from(root.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []),
    [],
  );
  const close = useCallback((restoreFocus: boolean) => {
    setOpen(false);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  useLayoutEffect(() => {
    const panel = panelRef.current;
    const button = triggerRef.current;
    if (!open || !panel || !button) return;
    panel.showPopover?.();
    const place = () => {
      const { x, y, origin } = placePanel(button, panel, align);
      panel.style.transformOrigin = origin;
      panel.style.left = `${x}px`;
      panel.style.top = `${y}px`;
    };
    place();
    window.addEventListener('scroll', place, { capture: true, passive: true });
    window.addEventListener('resize', place);
    return () => {
      window.removeEventListener('scroll', place, { capture: true });
      window.removeEventListener('resize', place);
    };
  }, [open, align]);

  useEffect(() => {
    if (!open) return;
    entries()[0]?.focus({ preventScroll: true });
    const onDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open, entries]);

  const onMenuKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const list = entries();
    const at = list.indexOf(document.activeElement as HTMLElement);
    const go = (index: number) => {
      event.preventDefault();
      list[(index + list.length) % list.length]?.focus();
    };
    if (event.key === 'ArrowDown') go(at + 1);
    else if (event.key === 'ArrowUp') go(at <= 0 ? list.length - 1 : at - 1);
    else if (event.key === 'Home') go(0);
    else if (event.key === 'End') go(list.length - 1);
    else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    } else if (event.key === 'Tab') close(true); // default Tab then moves on from the trigger
  };

  const triggerProps: MenuTriggerProps = {
    ref: triggerRef,
    'aria-haspopup': 'menu',
    'aria-expanded': open,
    onClick: () => setOpen((v) => !v),
    onKeyDown: (event) => {
      if (!open && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
        event.preventDefault();
        setOpen(true);
      }
    },
  };

  return (
    <div ref={root} className="relative">
      {trigger(triggerProps)}
      {open ? (
        <div
          ref={panelRef}
          popover="manual"
          role="menu"
          aria-label={label}
          aria-describedby={note ? noteId : undefined}
          onKeyDown={onMenuKey}
          className={cx(
            'os-menu fixed inset-auto z-(--layer-overlay) m-0 max-w-[calc(100vw-1rem)] rounded-control border border-border bg-surface p-1 text-text shadow-overlay',
            widthClass,
          )}
        >
          {note ? (
            // a menu may hold only its items: the line is read as the menu's description
            <p id={noteId} aria-hidden="true" className="px-3 pt-2 pb-1 text-small text-text-muted">
              {note}
            </p>
          ) : null}
          {items.map((item) => {
            const checkbox = item.checked !== undefined;
            return (
              // biome-ignore lint/a11y/useAriaPropsSupportedByRole: role is menuitemcheckbox whenever aria-checked is set
              <button
                key={item.key}
                type="button"
                role={checkbox ? 'menuitemcheckbox' : 'menuitem'}
                aria-checked={checkbox ? item.checked : undefined}
                tabIndex={-1}
                onClick={() => {
                  if (!checkbox) close(true);
                  item.onSelect();
                }}
                className={cx(
                  'flex min-h-11 pointer-coarse:min-h-11 w-full items-center justify-between gap-3 rounded-control px-3 text-start text-body hover:bg-fill',
                  item.danger ? 'text-danger' : 'text-text',
                )}
              >
                {item.label}
                {item.checked ? <Check aria-hidden="true" size={20} strokeWidth={1.75} /> : null}
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}
