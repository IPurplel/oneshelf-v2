import { Check } from 'lucide-react';
import {
  type KeyboardEvent,
  type ReactNode,
  type Ref,
  useCallback,
  useEffect,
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
  items: MenuItem[];
  trigger: (props: MenuTriggerProps) => ReactNode;
  /** Tailwind width class of the panel. */
  widthClass?: string;
  /** the side of the trigger the panel lines up with: start for a trigger at the page's start edge */
  align?: 'start' | 'end';
}

/** Whether a panel of this height has no room under the trigger, above the phone's bottom bar, but has it over it. */
function opensUp(trigger: DOMRect, height: number): boolean {
  const bar = document.querySelector('[data-bottom-bar]')?.getBoundingClientRect();
  const floor = bar && bar.height > 0 ? Math.min(window.innerHeight, bar.top) : window.innerHeight;
  return trigger.bottom + height > floor && trigger.top >= height;
}

/**
 * WAI-ARIA menu button: ArrowUp/Down (wrapping), Home/End, Escape closes and returns focus, Tab closes,
 * an outside press closes. Opening focuses the first item; ArrowDown/ArrowUp on the trigger opens too.
 */
export function Menu({ label, items, trigger, widthClass = 'w-56', align = 'end' }: MenuProps): ReactNode {
  const [open, setOpen] = useState(false);
  const [up, setUp] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  const entries = useCallback(
    () => Array.from(root.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []),
    [],
  );
  const close = useCallback((restoreFocus: boolean) => {
    setOpen(false);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  useLayoutEffect(() => {
    const panel = root.current?.querySelector('[role="menu"]');
    const button = triggerRef.current;
    if (open && panel && button)
      setUp(opensUp(button.getBoundingClientRect(), panel.getBoundingClientRect().height));
  }, [open]);

  useEffect(() => {
    if (!open) return;
    entries()[0]?.focus();
    // inside a scrolling column (the work page's sticky aside) the panel could open past its edge, clipped
    root.current?.querySelector('[role="menu"]')?.scrollIntoView?.({ block: 'nearest' });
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
          role="menu"
          aria-label={label}
          onKeyDown={onMenuKey}
          className={cx(
            'os-enter absolute z-(--layer-overlay) rounded-control bg-surface p-1 text-text shadow-overlay',
            align === 'end' ? 'end-0' : 'start-0',
            up ? 'bottom-full mb-1' : 'top-full mt-1',
            widthClass,
          )}
        >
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
