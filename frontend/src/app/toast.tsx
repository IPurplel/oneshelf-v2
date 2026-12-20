import { X } from 'lucide-react';
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { Button } from '../components/Button';
import { IconButton } from '../components/IconButton';
import { useT } from '../i18n';

const TOAST_MS = 4000;
/** A toast with an action (phase 4: "Unfollowed · Undo") stays long enough to reach the button (UX-FB-008). */
const TOAST_ACTION_MS = 8000;

export interface ToastAction {
  label: string;
  onClick: () => void;
}
export interface ToastOptions {
  action?: ToastAction;
}

interface ToastApi {
  /** A confirmation ("Added to shelf"). Errors are never toasts (DESIGN S-18): they stay inline. */
  confirm: (text: string, options?: ToastOptions) => void;
}
const Context = createContext<ToastApi>({ confirm: () => {} });
export const useToast = (): ToastApi => useContext(Context);

interface Item {
  id: number;
  text: string;
  action?: ToastAction;
}

/** One queue, one toast visible at a time; polite live region; pauses on hover and focus (review A1). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useT();
  const [queue, setQueue] = useState<Item[]>([]);
  const [paused, setPaused] = useState(false);
  const [shown, setShown] = useState(false);
  const current = queue[0];

  const confirm = useCallback((text: string, options?: ToastOptions) => {
    setQueue((q) => [...q, { id: Date.now() + q.length + Math.random(), text, action: options?.action }]);
  }, []);
  const api = useMemo<ToastApi>(() => ({ confirm }), [confirm]);
  const dismiss = useCallback(() => {
    setPaused(false);
    setQueue((q) => q.slice(1));
  }, []);

  const currentId = current?.id;
  const duration = current?.action ? TOAST_ACTION_MS : TOAST_MS;
  // fade in on the frame after mount
  useEffect(() => {
    setShown(false);
    if (currentId === undefined) return;
    const frame = requestAnimationFrame(() => setShown(true));
    return () => cancelAnimationFrame(frame);
  }, [currentId]);
  useEffect(() => {
    if (currentId === undefined || paused) return;
    const id = setTimeout(dismiss, duration);
    return () => clearTimeout(id);
  }, [currentId, paused, dismiss, duration]);

  return (
    <Context.Provider value={api}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed inset-x-4 bottom-[calc(4rem+env(safe-area-inset-bottom)+var(--space-3))] z-(--layer-toast) flex lg:inset-x-auto lg:start-6 lg:bottom-6"
      >
        {current ? (
          // biome-ignore lint/a11y/noStaticElementInteractions: hover/focus only pauses the timer; the dismiss button is the control
          <div
            key={current.id}
            onMouseEnter={() => setPaused(true)}
            onMouseLeave={() => setPaused(false)}
            onFocus={() => setPaused(true)}
            onBlur={() => setPaused(false)}
            className={`pointer-events-auto flex w-full items-center gap-1 rounded-control border border-border bg-surface ps-4 text-body text-text shadow-overlay transition-[opacity,transform] duration-(--dur-moderate) ease-enter lg:w-auto lg:max-w-96 motion-reduce:translate-y-0 ${
              shown ? 'translate-y-0 opacity-100' : 'translate-y-1 opacity-0'
            }`}
          >
            <span className="flex-1 py-3">{current.text}</span>
            {current.action ? (
              <Button
                variant="quiet"
                size="sm"
                onClick={() => {
                  const run = current.action?.onClick;
                  dismiss();
                  run?.();
                }}
              >
                {current.action.label}
              </Button>
            ) : null}
            <IconButton label={t('shell.toast.dismiss')} icon={X} onClick={dismiss} />
          </div>
        ) : null}
      </div>
    </Context.Provider>
  );
}
