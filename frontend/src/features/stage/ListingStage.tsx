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
import { StandingBook, standingTitle } from './StandingBook';

interface Props {
  /** the page's title line, first on the stage */
  top: ReactNode;
  /** what the list is ("New on …"): its name for assistive technology */
  heading: string;
  item: Listing | undefined;
  pending: boolean;
  sourceName: (id: string) => string;
  /** under the book, across the stage: a way to the other books */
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
    <Stage
      tint={tint}
      {...(item || pending ? { labelledBy: headingId } : {})}
      className={compact ? 'pt-2' : 'pt-4'}
    >
      {top}
      {/* the list is named for assistive technology; a sighted reader has the chosen site, or the name beside the counter */}
      {item || pending ? (
        <h2 id={headingId} className="sr-only">
          {heading}
        </h2>
      ) : null}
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
                className="border-0"
                onImage={(img) => setTint(dominantCoverColour(img))}
              />
            </div>
          }
          action={
            <>
              {resolve.isError ? (
                <ErrorState error={resolve.error} vars={{ source: sourceName(item.source_id) }} />
              ) : null}
              <Button
                variant="primary"
                className={compact ? '' : 'w-full sm:w-auto sm:px-6'}
                loading={resolve.isPending}
                onClick={open}
              >
                {t('stage.open')}
              </Button>
            </>
          }
          footer={step}
        >
          <h3
            dir="auto"
            className={cx(
              'os-title w-full text-balance font-title font-semibold',
              compact
                ? 'line-clamp-2 text-title-3 sm:text-title-1'
                : cx('line-clamp-3', standingTitle(item.title)),
            )}
          >
            {item.title}
          </h3>
          {item.creator ? (
            <p dir="auto" className="os-title w-full truncate text-small sm:text-body">
              {item.creator}
            </p>
          ) : null}
        </StandingBook>
      ) : pending ? (
        <StandingBook
          compact={compact}
          cover={<Skeleton className="aspect-[2/3] w-full" />}
          action={<Skeleton className={cx('h-11', compact ? 'w-32' : 'w-full sm:w-40')} />}
        >
          <Skeleton className="h-7 w-full max-w-64" />
          <Skeleton className="h-5 w-32" />
        </StandingBook>
      ) : (
        <div className="pb-4" />
      )}
    </Stage>
  );
}
