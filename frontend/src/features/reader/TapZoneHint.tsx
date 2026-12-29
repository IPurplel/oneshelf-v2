import { ChevronLeft, ChevronRight, PanelTop } from 'lucide-react';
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
  const icons = {
    next: dir === 'rtl' ? ChevronLeft : ChevronRight,
    menu: PanelTop,
    prev: dir === 'rtl' ? ChevronRight : ChevronLeft,
  };
  return (
    <button
      ref={button}
      type="button"
      aria-label={summary}
      onClick={dismiss}
      className="reader-ink absolute inset-0 z-(--layer-sticky) flex flex-col bg-reader-chrome-bg text-reader-chrome-text"
    >
      <span className="reader-top block">
        <span className="block px-2 pt-6 pb-5 text-center text-title-3 font-semibold">
          {t('reader.hint.title')}
        </span>
      </span>
      {/* the three thirds a finger will find, told apart by a line and nothing heavier */}
      <span
        dir="ltr"
        className="grid min-h-0 flex-1 grid-cols-3 divide-x divide-dashed divide-reader-chrome-muted border-y border-reader-chrome-muted/40"
      >
        {zones.map((zone) => {
          const Icon = icons[zone];
          return (
            <span
              key={zone}
              data-zone={zone}
              className="flex flex-col items-center justify-center gap-3 px-2 text-center text-title-3 font-medium"
            >
              <Icon aria-hidden="true" size={24} strokeWidth={1.75} />
              {labels[zone]}
            </span>
          );
        })}
      </span>
      <span className="reader-bottom block">
        <span className="flex flex-col items-center gap-3 py-5">
          <span className="text-small text-reader-chrome-muted">{t('reader.hint.swipe')}</span>
          <span className="inline-flex min-h-12 min-w-40 items-center justify-center rounded-control bg-reader-chrome-accent px-6 text-body font-medium text-reader-chrome-bg">
            {t('reader.hint.dismiss')}
          </span>
        </span>
      </span>
    </button>
  );
}
