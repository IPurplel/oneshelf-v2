import { ChevronLeft, ChevronRight } from 'lucide-react';
import { type ReactNode, useEffect, useId, useLayoutEffect, useState } from 'react';
import type { Listing } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ErrorState } from '../../components/ErrorState';
import { IconButton } from '../../components/IconButton';
import { useStageGround } from '../../components/Stage';
import { useT } from '../../i18n';
import { dominantCoverColour } from '../../lib/coverTint';
import { cx } from '../../lib/cx';
import { joinedWords } from '../../lib/joinedWords';
import { toResolveRequest } from '../home/LatestRow';
import { useResolve } from '../search/hooks';

/** No more than this many next covers; as many of them stand whole as the width allows. */
const QUEUE_MAX = 8;

/** A small cover is drawn at most this much over its own pixels: a smaller sharp book beats a large blurred one. */
const MAX_ENLARGE = 1.25;

/** Titles longer than this (in characters) would be cut at the display size, so they take the next size down. */
const LONG_TITLE = 40;
const LONG_TITLE_COMPACT = 22;

interface BookStageProps {
  heading: string;
  items: Listing[];
  /** nothing to show yet, but there will be: the stage keeps its place */
  pending: boolean;
  sourceName: (id: string) => string;
  /** a strip above the book, in the stage's colours (Discover's title and sites). With it the list's name and each book's
   * site are not written out again: the chosen site says both. */
  top?: ReactNode;
}

/** DESIGN §7 "Stage" (owner's choice, 2026-12-25), desktop only: one large work on the colour of its cover, its words, and
 * the next ones filling the rest of the width, all standing on the stage's lower edge. It moves only when the reader moves it. The Shell's top bar takes the same colour. */
export function BookStage({ heading, items, pending, sourceName, top }: BookStageProps) {
  const { t, formatNumber } = useT();
  const resolve = useResolve();
  const headingId = useId();
  // another list (Discover's next site) starts at its first book
  const [place, setPlace] = useState({ at: 0, of: heading });
  const at = place.of === heading ? place.at : 0;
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

  useStageGround(tint, visible);
  // the colour stays with the last book until the next cover is here; a book without a cover has the plain one
  const coverId = item?.cover_id ?? null;
  useEffect(() => {
    if (!coverId) setTint(null);
  }, [coverId]);

  // only whole covers stand in the row: one that does not fit wraps out of sight and is out of the keyboard's way too
  const [row, setRow] = useState<HTMLUListElement | null>(null);
  useLayoutEffect(() => {
    if (!row) return;
    const keepWhole = () => {
      const items = Array.from(row.children) as HTMLElement[];
      const line = (items[0]?.offsetTop ?? 0) + (items[0]?.offsetHeight ?? 0);
      for (const li of items) li.inert = li.offsetTop >= line && line > 0;
    };
    keepWhole();
    const observer = new ResizeObserver(keepWhole);
    observer.observe(row);
    return () => observer.disconnect();
  });

  const ownWidth = coverId ? widths[coverId] : undefined;

  if (!visible) return null;

  const go = (step: number) => {
    setMove(step > 0 ? 'next' : 'prev');
    setPlace({ at: (((index + step) % count) + count) % count, of: heading });
    resolve.reset();
  };
  const queue = item
    ? Array.from({ length: Math.min(QUEUE_MAX, count - 1) }, (_, k) => ({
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
      {/* first in the section, so it comes before the book's title; written for the eye beside the counter */}
      <h2 id={headingId} className="sr-only">
        {heading}
      </h2>
      {item || pending ? (
        <div
          className={cx(
            'flex items-end gap-6 ps-[max(2rem,calc((100cqw-var(--page-max))/2+2rem))] xl:gap-12',
            top ? 'h-[calc(var(--stage-h)+1.5rem)] pt-4' : 'h-[calc(var(--stage-h)+2.5rem)] pt-8',
          )}
        >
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
                  className="border-0"
                  onImage={(img) => {
                    setTint(dominantCoverColour(img));
                    measured(item.cover_id, img);
                  }}
                />
              </div>
              <div className="flex h-(--stage-h) w-[clamp(17rem,24vw,30rem)] shrink-0 flex-col justify-center pb-4">
                <div
                  key={`text-${index}`}
                  data-move={move}
                  className="os-stage-text flex min-h-0 flex-col gap-2"
                >
                  <h3
                    dir="auto"
                    className={cx(
                      'os-title shrink-0 text-balance font-title font-semibold @max-4xl:line-clamp-3 @max-4xl:text-title-1',
                      item.title.length > (top ? LONG_TITLE_COMPACT : LONG_TITLE)
                        ? 'line-clamp-3 text-title-1'
                        : cx('text-display', top ? 'line-clamp-2' : 'line-clamp-3'),
                    )}
                  >
                    {joinedWords(item.title)}
                  </h3>
                  {item.creator ? (
                    <p dir="auto" className="os-title truncate shrink-0 text-lead">
                      {item.creator}
                    </p>
                  ) : null}
                  {item.description ? (
                    <div className="os-stage-blurb min-h-0 shrink basis-[3lh] text-body @4xl:text-lead">
                      <p dir="auto" className="os-title line-clamp-3">
                        {item.description}
                      </p>
                    </div>
                  ) : null}
                  {resolve.isError ? (
                    <ErrorState error={resolve.error} vars={{ source: sourceName(item.source_id) }} />
                  ) : null}
                  <div className="mt-3 flex shrink-0 items-center gap-4">
                    <Button
                      variant="primary"
                      className="shrink-0 px-6"
                      loading={resolve.isPending}
                      onClick={() => resolve.mutate(toResolveRequest(item))}
                    >
                      {t('stage.open')}
                    </Button>
                    {/* a webcomic's site can carry its author's name: said once */}
                    {top || sourceName(item.source_id) === item.creator ? null : (
                      <span dir="auto" className="os-title line-clamp-2 min-w-0 text-small text-text-muted">
                        {sourceName(item.source_id)}
                      </span>
                    )}
                  </div>
                </div>
              </div>
              {count > 1 ? (
                <div className="flex h-(--stage-h) min-w-0 flex-1 flex-col justify-end gap-3 pe-[max(2rem,calc((100cqw-var(--page-max))/2+2rem))]">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                    {top ? null : (
                      <span aria-hidden="true" className="text-body font-medium">
                        {heading}
                      </span>
                    )}
                    <span
                      aria-live="polite"
                      className={cx(
                        'whitespace-nowrap text-small text-text-muted tabular-nums',
                        top ? 'ms-auto' : null,
                      )}
                    >
                      <span className="sr-only">
                        <bdi>{item.title}</bdi>
                      </span>
                      <bdi>
                        {t('stage.position', { n: formatNumber(index + 1), total: formatNumber(count) })}
                      </bdi>
                    </span>
                    <div className={cx('flex gap-2', !top && 'ms-auto')}>
                      <IconButton
                        label={t('stage.prev')}
                        icon={ChevronLeft}
                        mirrorInRtl
                        tipAtEnd
                        className="bg-fill"
                        onClick={() => go(-1)}
                      />
                      <IconButton
                        label={t('stage.next')}
                        icon={ChevronRight}
                        mirrorInRtl
                        tipAtEnd
                        className="bg-fill"
                        onClick={() => go(1)}
                      />
                    </div>
                  </div>
                  {/* one row of whole covers: the ones that wrap get no height, are hidden, and are inert */}
                  <ul
                    ref={setRow}
                    className="m-0 grid list-none auto-rows-[0] grid-cols-[repeat(auto-fill,minmax(6rem,1fr))] xl:grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))] grid-rows-[auto] items-start gap-x-4 p-0 pt-1 [&>li[inert]]:invisible"
                  >
                    {queue.map(({ next, step }) => (
                      <li key={`${next.source_id}:${next.source_key}`} className="min-w-0">
                        <button
                          type="button"
                          aria-label={t('stage.show', { title: next.title })}
                          onClick={() => go(step)}
                          // it stands on the stage's edge, which would cut the focus ring: up by as much as the ring takes
                          className="block w-full text-start focus-visible:-translate-y-[calc(var(--focus-width)+var(--focus-offset))]"
                        >
                          <span aria-hidden="true" className="block">
                            <Cover
                              coverId={next.cover_id}
                              title={next.title}
                              size="lg"
                              lift
                              onImage={(img) => measured(next.cover_id, img)}
                              className="border-0"
                            />
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
