import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import type { PagedDirection } from './direction';
import { useMediaQuery } from './useMediaQuery';

export const READER_HINT_KEY = 'oneshelf.readerHint.v1';

function seen(): boolean {
  try {
    return localStorage.getItem(READER_HINT_KEY) !== null;
  } catch {
    return false;
  }
}

/** One-time first-run overlay on touch devices naming the three tap zones for this work's direction
 * (DESIGN §7.1). Solid reader-chrome colours, no blur; any tap or key dismisses it for good. */
export function TapZoneHint({ dir }: { dir: PagedDirection }) {
  const { t } = useT();
  const coarse = useMediaQuery('(pointer: coarse)');
  const [open, setOpen] = useState(() => !seen());
  const button = useRef<HTMLButtonElement>(null);
  const visible = coarse && open;

  const dismiss = () => {
    try {
      localStorage.setItem(READER_HINT_KEY, '1');
    } catch {
      /* private mode: it just shows again next time */
    }
    setOpen(false);
  };

  // biome-ignore lint/correctness/useExhaustiveDependencies: dismiss only closes over stable setters
  useEffect(() => {
    if (!visible) return;
    button.current?.focus();
    document.addEventListener('keydown', dismiss);
    return () => document.removeEventListener('keydown', dismiss);
  }, [visible]);

  if (!visible) return null;
  const labels = { prev: t('reader.hint.prev'), menu: t('reader.hint.menu'), next: t('reader.hint.next') };
  // physical left-to-right: an RTL work turns forward on the left third (DESIGN §11)
  const zones = dir === 'rtl' ? (['next', 'menu', 'prev'] as const) : (['prev', 'menu', 'next'] as const);
  const summary = `${zones.map((z) => labels[z]).join(' · ')}. ${t('reader.hint.dismiss')}`;
  return (
    <button
      ref={button}
      type="button"
      aria-label={summary}
      onClick={dismiss}
      className="reader-ink absolute inset-0 z-(--layer-sticky) flex flex-col bg-reader-chrome-bg/94 text-reader-chrome-text"
    >
      <span dir="ltr" className="grid min-h-0 flex-1 grid-cols-3">
        {zones.map((zone, i) => (
          <span
            key={zone}
            data-zone={zone}
            className={`flex items-center justify-center px-2 text-center text-lead font-medium ${
              i > 0 ? 'border-s border-reader-chrome-muted/50' : ''
            }`}
          >
            {labels[zone]}
          </span>
        ))}
      </span>
      <span className="reader-bottom py-4 text-center text-body text-reader-chrome-muted">
        {t('reader.hint.dismiss')}
      </span>
    </button>
  );
}
