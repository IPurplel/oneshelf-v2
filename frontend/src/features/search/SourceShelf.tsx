import { useQueries } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import { type CSSProperties, memo, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError } from '../../api/client';
import { keys } from '../../api/keys';
import { fetchSearch } from '../../api/multiSource';
import type { ContentType, Listing, SourceInfo } from '../../api/types';
import { BookTile } from '../../components/BookTile';
import { COVER_ROW, COVER_ROW_ITEM } from '../../components/coverGrid';
import { ErrorState } from '../../components/ErrorState';
import { PlaceLine } from '../../components/PlaceLine';
import { RowArrows, useRowArrows } from '../../components/RowArrows';
import { SectionHeader } from '../../components/SectionHeader';
import { Skeleton } from '../../components/Skeleton';
import { Spinner } from '../../components/Spinner';
import { useT } from '../../i18n';
import { isVisitorCheck } from '../../i18n/errors';
import { cx } from '../../lib/cx';
import { Creator } from '../shelf/Creator';
import { Pending } from '../shelf/Pending';
import { isUrl } from './hooks';
import { booksInSight, useCoversReady } from './rowSight';

export type Kind = 'all' | 'comics' | 'books';
const KINDS: Record<Exclude<Kind, 'all'>, readonly ContentType[]> = {
  comics: ['manga', 'manhwa', 'manhua', 'comic'],
  books: ['book', 'novel', 'paper'],
};
export const isKind = (type: ContentType, kind: Kind) => kind === 'all' || KINDS[kind].includes(type);

export const holdsKind = (source: SourceInfo, kind: Kind) => source.kinds.some((k) => isKind(k, kind));

/** What a source has said so far. */
export interface Report {
  state: 'loading' | 'failed' | 'empty' | 'found';
  items: Listing[];
}

interface Props {
  source: SourceInfo;
  q: string;
  langs: string[];
  kind: Kind;
  languageName: (tag: string) => string;
  onOpen: (listing: Listing, fromLink?: boolean) => void;
  onReport: (sourceId: string, report: Report) => void;
  autoOpen: boolean;
  /** one of the first shelves, on screen without scrolling */
  top: boolean;
}

/** One source: its shelf of covers, its own loading and error state, its own pages (DESIGN §7, UX-ERROR-005). Drawn again
 * only for its own news: the screen redraws at every site's answer, and with 40 books a site that is felt on a phone. */
export const SourceShelf = memo(function SourceShelf({
  source,
  q,
  langs,
  kind,
  languageName,
  onOpen,
  onReport,
  autoOpen,
  top,
}: Props) {
  const { t, lang } = useT();
  const { ref, arrows } = useRowArrows<HTMLUListElement>();
  const [pages, setPages] = useState(1);
  const queries = useQueries({
    queries: Array.from({ length: pages }, (_, i) => ({
      queryKey: keys.search(source.id, q, i + 1, langs),
      queryFn: ({ signal }: { signal: AbortSignal }) => fetchSearch(source.id, q, i + 1, langs, signal),
    })),
  });

  const first = queries[0];
  const last = queries[queries.length - 1];
  // --i restarts at 0 on every appended page, so "More" never re-staggers the covers already shown
  const rows = queries.flatMap((query) => (query.data?.items ?? []).map((item, i) => ({ item, i })));
  const items = rows.map((row) => row.item);
  const failure = queries.find((query) => query.isError)?.error ?? null;
  const loading = queries.some((query) => query.isPending);
  const nextPage = last?.data?.next_page ?? null;
  const hiddenByFilter = queries.reduce((n, query) => n + (query.data?.hidden_by_filter ?? 0), 0);

  // CATALOG_BUILDING and SOURCE_RATE_LIMITED retry by themselves after retry_after.
  const waitFor =
    failure instanceof ApiError &&
    (failure.code === 'CATALOG_BUILDING' || failure.code === 'SOURCE_RATE_LIMITED')
      ? (failure.body?.retry_after ?? 15)
      : null;
  const refetchFailed = () => {
    for (const query of queries) if (query.isError) void query.refetch();
  };
  const refetchRef = useRef(refetchFailed);
  refetchRef.current = refetchFailed;
  useEffect(() => {
    if (waitFor === null) return;
    const id = setTimeout(() => refetchRef.current(), waitFor * 1000);
    return () => clearTimeout(id);
  }, [waitFor]);

  // A pasted link resolves to one work: open it without a click (once).
  const opened = useRef(false);
  const only =
    first?.data?.resolved_from_url && first.data.items.length === 1 ? first.data.items[0] : undefined;
  useEffect(() => {
    if (autoOpen && only && !opened.current) {
      opened.current = true;
      onOpen(only, true);
    }
  }, [autoOpen, only, onOpen]);

  const [sight] = useState(() => booksInSight('search'));
  const ready = useCoversReady(items.length, sight);

  // Hidden results or a further page are something to say, so such a source keeps its own shelf.
  const nothing = items.length === 0 && hiddenByFilter === 0 && nextPage === null;
  const state: Report['state'] =
    failure && items.length === 0
      ? 'failed'
      : loading && items.length === 0
        ? 'loading'
        : nothing
          ? 'empty'
          : 'found';
  const itemsRef = useRef(items);
  itemsRef.current = items;
  const signature = items.map((item) => item.source_key).join('\n');
  // biome-ignore lint/correctness/useExhaustiveDependencies: the signature stands for the items
  useEffect(
    () => onReport(source.id, { state, items: itemsRef.current }),
    [onReport, source.id, state, signature],
  );

  const languagesOf = useMemo(() => {
    const list = new Intl.ListFormat(lang, { style: 'narrow', type: 'unit' });
    return (item: Listing) => list.format(item.languages.slice(0, 3).map(languageName));
  }, [lang, languageName]);

  const headingId = `src-${source.id}`;
  // a site that holds none of the chosen kind steps aside altogether, whatever its state
  if (!holdsKind(source, kind)) return null;
  if (state === 'empty' && !autoOpen) return null; // named in the one line of NoResults

  // Out of the server's reach, the site may still open in this person's own browser, on the same search.
  const bySelf =
    failure instanceof ApiError && failure.code === 'SOURCE_UNAVAILABLE' && source.search_url && !isUrl(q)
      ? `${source.search_url}${encodeURIComponent(q)}`
      : null;
  const error = failure ? (
    <ErrorState
      className="sm:flex-row sm:items-center sm:justify-between"
      error={failure}
      vars={{ source: source.name }}
      action={
        bySelf ? (
          <a
            href={bySelf}
            target="_blank"
            rel="noopener noreferrer"
            className="os-press inline-flex min-h-11 items-center justify-center gap-2 rounded-control bg-fill px-4 text-body font-medium text-text no-underline hover:bg-fill-strong"
          >
            {t('search.onSite', { source: source.name })}
            <ExternalLink aria-hidden="true" size={20} strokeWidth={1.75} />
          </a>
        ) : undefined
      }
      // asking again cannot pass a visitor check, so the browser is the one way on
      {...(waitFor === null && !(bySelf && isVisitorCheck(failure)) ? { onRetry: refetchFailed } : {})}
    />
  ) : null;

  if (state === 'failed')
    return (
      <section
        aria-labelledby={headingId}
        tabIndex={-1}
        className="flex scroll-mt-40 flex-col gap-1 border-t border-border pt-3"
      >
        <h2 id={headingId} className="sr-only">
          <bdi>{source.name}</bdi>
        </h2>
        {error}
      </section>
    );

  const visible = rows.filter(({ item }) => isKind(item.content_type, kind));
  if (kind !== 'all' && state === 'found' && visible.length === 0 && nextPage === null) return null;

  // focusable, so that a jump from the list of sites lands here
  return (
    <section aria-labelledby={headingId} tabIndex={-1} className="flex scroll-mt-40 flex-col gap-2">
      <SectionHeader
        id={headingId}
        title={<bdi>{source.name}</bdi>}
        {...(state === 'loading' ? {} : { count: visible.length })}
        arrows={<RowArrows {...arrows} name={source.name} />}
      />

      {state === 'loading' ? (
        <Pending>
          <div aria-hidden="true" className={cx(COVER_ROW, 'overflow-hidden')}>
            {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
              <div key={i} className={COVER_ROW_ITEM}>
                <Skeleton className="aspect-[2/3] w-full" />
                <PlaceLine value={null} className="mt-1" />
                <Skeleton className="mt-3 h-5 w-5/6" />
                <Skeleton className="mt-1 h-4 w-1/2" />
              </div>
            ))}
          </div>
        </Pending>
      ) : visible.length === 0 && nextPage === null ? (
        hiddenByFilter > 0 ? null : (
          <p className="text-body text-text-muted">{t('search.none', { q, source: source.name })}</p>
        )
      ) : (
        <ul ref={ref} className={cx(COVER_ROW, 'os-stagger')}>
          {visible.map(({ item, i }, place) => (
            <li
              key={`${item.source_id}:${item.source_key}`}
              className={COVER_ROW_ITEM}
              style={{ '--i': i } as CSSProperties}
            >
              <Result
                item={item}
                first={langs[0] ?? lang}
                languagesOf={languagesOf}
                onOpen={onOpen}
                shown={top && place < sight}
                later={place >= ready}
              />
            </li>
          ))}
          {nextPage !== null && !failure ? (
            <li className={COVER_ROW_ITEM}>
              <button
                type="button"
                aria-busy={loading || undefined}
                onClick={() => {
                  if (!loading) setPages(nextPage);
                }}
                className="os-press flex aspect-[2/3] w-full flex-col items-center justify-center gap-3 rounded-cover bg-fill p-3 text-center text-small font-medium hover:bg-fill-strong"
              >
                {loading ? <Spinner decorative /> : null}
                <span>{t('search.more', { source: source.name })}</span>
              </button>
            </li>
          ) : null}
        </ul>
      )}

      {error}

      {hiddenByFilter > 0 && !failure && !loading ? (
        <p className="text-small text-text-muted">{t('search.filtered')}</p>
      ) : null}
    </section>
  );
});

/** One book of the shelf; kept apart so that the shelf's arrows and its next page do not draw every book again. */
const Result = memo(function Result({
  item,
  first,
  languagesOf,
  onOpen,
  shown,
  later,
}: {
  item: Listing;
  /** the language this person reads first */
  first: string;
  languagesOf: (item: Listing) => string;
  onOpen: Props['onOpen'];
  /** on screen as soon as it is drawn */
  shown: boolean;
  /** its cover waits until the page is idle */
  later: boolean;
}) {
  const { lang } = useT();
  // the author; the language only where it is not the one this person reads first, or there is no author
  const other = item.languages.some((l) => l.toLowerCase() !== first.toLowerCase());
  const languages = other || !item.creator ? languagesOf(item) : '';
  const caption = item.creator ? (
    <span className="flex">
      <span className="max-w-full shrink-0">
        <Creator name={item.creator} />
      </span>
      {languages ? (
        <span className="min-w-0 truncate whitespace-pre">{`${lang === 'ar' ? '، ' : ', '}${languages}`}</span>
      ) : null}
    </span>
  ) : (
    languages || null
  );
  return (
    <BookTile
      onOpen={() => onOpen(item)}
      title={item.title}
      coverId={item.cover_id}
      caption={caption}
      first={shown}
      later={later}
    />
  );
});
