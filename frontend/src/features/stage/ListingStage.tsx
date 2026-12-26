import { type ReactNode, useEffect, useId, useState } from 'react';
import type { Listing } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { Stage } from '../../components/Stage';
import { useT } from '../../i18n';
import { dominantCoverColour } from '../../lib/coverTint';
import { cx } from '../../lib/cx';
import { toResolveRequest } from '../home/LatestRow';
import { useResolve } from '../search/hooks';
import { StandingBook } from './StandingBook';

interface Props {
  /** the page's title line, first on the stage */
  top: ReactNode;
  /** what the book is ("New on …") */
  heading: string;
  item: Listing | undefined;
  pending: boolean;
  sourceName: (id: string) => string;
  /** beside the button: a way to the other books */
  step?: ReactNode;
  compact?: boolean;
}

/** A phone or tablet stage for one work of a site: cover, title, author and the button that opens its page. */
export function ListingStage({ top, heading, item, pending, sourceName, step, compact = false }: Props) {
  const { t } = useT();
  const resolve = useResolve();
  const headingId = useId();
  const [tint, setTint] = useState<string | null>(null);
  const coverId = item?.cover_id ?? null;
  // the colour stays with the last book until the next cover is here; a book without a cover has the plain one
  useEffect(() => {
    if (!coverId) setTint(null);
  }, [coverId]);
  const itemKey = item ? `${item.source_id}:${item.source_key}` : '';
  const { reset } = resolve;
  // biome-ignore lint/correctness/useExhaustiveDependencies: another book leaves the last one's error behind
  useEffect(() => reset(), [itemKey, reset]);
  const open = () => item && resolve.mutate(toResolveRequest(item));

  return (
    <Stage tint={tint} {...(item || pending ? { labelledBy: headingId } : {})} className="pt-4">
      {top}
      {item ? (
        <StandingBook
          compact={compact}
          cover={
            <div aria-hidden="true" onClick={open}>
              <Cover
                key={itemKey}
                coverId={item.cover_id}
                title={item.title}
                size="lg"
                className="rounded-b-none border-0"
                onImage={(img) => setTint(dominantCoverColour(img))}
              />
            </div>
          }
        >
          <h2 id={headingId} className="text-small font-medium text-text-muted">
            {heading}
          </h2>
          <h3
            dir="auto"
            className={cx(
              'os-title line-clamp-3 w-full text-balance font-read font-semibold',
              compact ? 'text-title-3 sm:text-title-1' : 'text-title-1 sm:text-display',
            )}
          >
            {item.title}
          </h3>
          {item.creator ? (
            <p dir="auto" className="os-title truncate text-body">
              {item.creator}
            </p>
          ) : null}
          {resolve.isError ? (
            <ErrorState error={resolve.error} vars={{ source: sourceName(item.source_id) }} />
          ) : null}
          <div className={cx('flex w-full flex-wrap items-center gap-3', compact ? '' : 'mt-1')}>
            <Button
              variant="primary"
              className={compact ? '' : 'w-full sm:w-auto sm:px-6'}
              loading={resolve.isPending}
              onClick={open}
            >
              {t('stage.open')}
            </Button>
            {step}
          </div>
        </StandingBook>
      ) : pending ? (
        <>
          <h2 id={headingId} className="sr-only">
            {heading}
          </h2>
          <div
            aria-hidden="true"
            className={cx('flex pt-4', compact ? 'justify-start' : 'justify-center sm:justify-start')}
          >
            <Skeleton
              className={cx('aspect-[2/3] rounded-b-none', compact ? 'w-28 sm:w-40' : 'w-44 sm:w-56')}
            />
          </div>
        </>
      ) : (
        <div className="pb-4" />
      )}
    </Stage>
  );
}
