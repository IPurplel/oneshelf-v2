import { ChevronLeft, ChevronRight } from 'lucide-react';
import { type CSSProperties, type ReactNode, useEffect, useId, useLayoutEffect, useState } from 'react';
import type { Listing } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ErrorState } from '../../components/ErrorState';
import { IconButton } from '../../components/IconButton';
import { useT } from '../../i18n';
import { dominantCoverColour } from '../../lib/coverTint';
import { cx } from '../../lib/cx';
import { toResolveRequest } from '../home/LatestRow';
import { useResolve } from '../search/hooks';

/** The next covers get smaller along the row: each one's height as a share of the stage's (the preview's proportions). */
const QUEUE = [0.58, 0.5, 0.435, 0.385, 0.34, 0.31, 0.28, 0.26];

/** A small cover is drawn at most this much over its own pixels: a smaller sharp book beats a large blurred one. */
const MAX_ENLARGE = 1.25;

interface BookStageProps {
  heading: string;
  items: Listing[];
  /** nothing to show yet, but there will be: the stage keeps its place */
  pending: boolean;
  sourceName: (id: string) => string;
  /** a strip above the book, in the stage's colours (Discover's title and sites) */
  top?: ReactNode;
}

/** DESIGN §7 "Stage" (owner's choice, 2026-12-25), desktop only: one large work on the colour of its cover, the next ones
 * in a row beside it. It moves only when the reader moves it. The Shell's top bar takes the same colour. */
export function BookStage({ heading, items, pending, sourceName, top }: BookStageProps) {
  const { t, formatNumber } = useT();
  const resolve = useResolve();
  const headingId = useId();
  const [at, setAt] = useState(0);
  const [move, setMove] = useState<'next' | 'prev' | null>(null);
  const [tint, setTint] = useState<string | null>(null);
  // covers in the row load before they come forward, so the size is mostly known by then
  const [widths, setWidths] = useState<Record<string, number>>({});
  const measured = (id: string | null, img: HTMLImageElement) => {
    if (id && img.naturalWidth > 0 && widths[id] !== img.naturalWidth)
      setWidths((old) => ({ ...old, [id]: img.naturalWidth }));
  };
  const count = items.length;
  const index = count > 0 ? at % count : 0;
  const item = items[index];
  const visible = item !== undefined || pending || top !== undefined;

  useLayoutEffect(() => {
    if (!visible) return;
    const root = document.documentElement;
    root.setAttribute('data-stage', '');
    return () => root.removeAttribute('data-stage');
  }, [visible]);
  useLayoutEffect(() => {
    const root = document.documentElement;
    if (tint) root.style.setProperty('--stage-tint', tint);
    return () => {
      root.style.removeProperty('--stage-tint');
    };
  }, [tint]);
  // the colour stays with the last book until the next cover is here; a book without a cover has the plain one
  const coverId = item?.cover_id ?? null;
  useEffect(() => {
    if (!coverId) setTint(null);
  }, [coverId]);

  const ownWidth = coverId ? widths[coverId] : undefined;

  if (!visible) return null;

  const go = (step: number) => {
    setMove(step > 0 ? 'next' : 'prev');
    setAt((((index + step) % count) + count) % count);
    resolve.reset();
  };
  const queue = item
    ? QUEUE.slice(0, count - 1).map((share, k) => ({
        share,
        step: k + 1,
        next: items[(index + k + 1) % count] as Listing,
      }))
    : [];

  return (
    <section
      aria-labelledby={headingId}
      className="os-stage @container overflow-hidden"
      {...(top ? { 'data-compact': '' } : {})}
    >
      {top ? (
        <div className="px-[max(2rem,calc((100cqw-var(--page-max))/2+2rem))] pt-5 pb-2">{top}</div>
      ) : null}
      {item || pending ? (
        <div className="flex h-[calc(var(--stage-h)+1.5rem)] items-end ps-[max(2rem,calc((100cqw-var(--page-max))/2+2rem))] gap-8 pt-5 xl:gap-12">
          {item ? (
            <>
              <div
                key={`cover-${index}`}
                data-move={move}
                style={ownWidth ? { maxWidth: `${Math.round(ownWidth * MAX_ENLARGE)}px` } : undefined}
                className="os-stage-cover w-[calc(var(--stage-h)*2/3)] shrink-0"
              >
                <Cover
                  coverId={item.cover_id}
                  title={item.title}
                  size="lg"
                  className="rounded-b-none border-0"
                  onImage={(img) => {
                    setTint(dominantCoverColour(img));
                    measured(item.cover_id, img);
                  }}
                />
              </div>
              <div className="flex h-(--stage-h) w-[clamp(17rem,27vw,26rem)] shrink-0 flex-col gap-2 pb-6">
                <h2 id={headingId} className="shrink-0 text-body font-medium">
                  {heading}
                </h2>
                <div
                  key={`text-${index}`}
                  data-move={move}
                  className="os-stage-text flex min-h-0 flex-1 flex-col gap-2 pt-3"
                >
                  <h3
                    dir="auto"
                    className={cx(
                      'os-title shrink-0 text-balance font-read text-display font-semibold',
                      top ? 'line-clamp-2' : 'line-clamp-3',
                    )}
                  >
                    {item.title}
                  </h3>
                  {item.creator ? (
                    <p className="line-clamp-1 shrink-0 text-lead">
                      <bdi>{item.creator}</bdi>
                    </p>
                  ) : null}
                  {item.description ? (
                    <div className="min-h-0 overflow-hidden">
                      <p dir="auto" className="os-title line-clamp-3 text-body">
                        {item.description}
                      </p>
                    </div>
                  ) : null}
                  {resolve.isError ? (
                    <ErrorState error={resolve.error} vars={{ source: sourceName(item.source_id) }} />
                  ) : null}
                  <div className="mt-auto flex shrink-0 items-center gap-4 pt-2">
                    <Button
                      variant="primary"
                      className="shrink-0 px-6"
                      loading={resolve.isPending}
                      onClick={() => resolve.mutate(toResolveRequest(item))}
                    >
                      {t('stage.open')}
                    </Button>
                    <span className="min-w-0 truncate text-small text-text-muted">
                      <bdi>{sourceName(item.source_id)}</bdi>
                    </span>
                  </div>
                </div>
              </div>
              {count > 1 ? (
                <div className="flex h-(--stage-h) min-w-0 flex-1 flex-col justify-between">
                  <div className="flex items-center justify-end gap-3 pe-[max(2rem,calc((100cqw-var(--page-max))/2+2rem))]">
                    <span aria-live="polite" className="text-small tabular-nums">
                      <span className="sr-only">
                        <bdi>{item.title}</bdi>
                      </span>
                      <bdi>
                        {t('stage.position', { n: formatNumber(index + 1), total: formatNumber(count) })}
                      </bdi>
                    </span>
                    <div className="flex gap-2">
                      <IconButton
                        label={t('stage.prev')}
                        icon={ChevronLeft}
                        mirrorInRtl
                        tipAtEnd
                        className="border border-border-strong"
                        onClick={() => go(-1)}
                      />
                      <IconButton
                        label={t('stage.next')}
                        icon={ChevronRight}
                        mirrorInRtl
                        tipAtEnd
                        className="border border-border-strong"
                        onClick={() => go(1)}
                      />
                    </div>
                  </div>
                  <ul className="m-0 flex list-none items-end gap-5 p-0">
                    {queue.map(({ next, share, step }) => (
                      <li
                        key={`${next.source_id}:${next.source_key}`}
                        style={{ '--share': share } as CSSProperties}
                        className="w-[calc(var(--stage-h)*var(--share)*2/3)] shrink-0"
                      >
                        <button
                          type="button"
                          aria-label={t('stage.show', { title: next.title })}
                          onClick={() => go(step)}
                          className="block w-full text-start"
                        >
                          <span aria-hidden="true" className="block">
                            <Cover
                              coverId={next.cover_id}
                              title={next.title}
                              size="lg"
                              lift
                              onImage={(img) => measured(next.cover_id, img)}
                              className="rounded-b-none border-0"
                            />
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          ) : (
            <h2 id={headingId} className="sr-only">
              {heading}
            </h2>
          )}
        </div>
      ) : (
        <h2 id={headingId} className="sr-only">
          {heading}
        </h2>
      )}
    </section>
  );
}
