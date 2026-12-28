import { ChevronLeft, ChevronRight } from 'lucide-react';
import { type ReactNode, useState } from 'react';
import type { SourceInfo } from '../../api/types';
import { IconButton } from '../../components/IconButton';
import { useT } from '../../i18n';
import { ListingStage } from './ListingStage';
import { useHomePicks } from './useHomePicks';

/** Home's stage on a phone or tablet while nothing is being read: one pick at a time, stepped by hand only. With no picks
 * at all, `fallback` stands where it would. */
export function PicksStage({
  sources,
  ready,
  top,
  fallback,
}: {
  sources: SourceInfo[];
  ready: boolean;
  top: ReactNode;
  fallback: ReactNode;
}) {
  const { t, formatNumber } = useT();
  const { items, pending } = useHomePicks(sources, ready);
  const [at, setAt] = useState(0);
  const count = items.length;
  if (count === 0 && !pending) return fallback;
  const index = count > 0 ? at % count : 0;
  const go = (by: number) => setAt((index + by + count) % count);
  return (
    <ListingStage
      top={top}
      heading={t('stage.home')}
      item={items[index]}
      pending={pending}
      sourceName={(id) => sources.find((s) => s.id === id)?.name ?? ''}
      step={
        count > 1 ? (
          <div className="flex w-full items-center gap-2">
            {/* said once: the heading carries the name for assistive technology */}
            <span aria-hidden="true" className="min-w-0 flex-1 text-small text-text-muted">
              {t('stage.home')}
            </span>
            <IconButton
              label={t('stage.prev')}
              icon={ChevronLeft}
              mirrorInRtl
              className="bg-fill"
              onClick={() => go(-1)}
            />
            <span aria-live="polite" className="min-w-14 text-center text-small tabular-nums">
              <span className="sr-only">
                <bdi>{items[index]?.title}</bdi>
              </span>
              <bdi>{t('stage.position', { n: formatNumber(index + 1), total: formatNumber(count) })}</bdi>
            </span>
            <IconButton
              label={t('stage.next')}
              icon={ChevronRight}
              mirrorInRtl
              tipAtEnd
              className="bg-fill"
              onClick={() => go(1)}
            />
          </div>
        ) : null
      }
    />
  );
}
