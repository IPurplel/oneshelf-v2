import { ClipboardPaste } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { useSession } from '../../api/session';
import type { Listing, SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { PageHeader } from '../../components/PageHeader';
import { SearchField } from '../../components/SearchField';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useDiscoverSources } from '../discover/hooks';
import { Pending } from '../shelf/Pending';
import { Closest, type Hit, useClosest } from './Closest';
import { EmptySearch, LinkOnlyNote } from './EmptySearch';
import {
  isArabicQuery,
  isUrl,
  openLanguages,
  sourceForUrl,
  sourceOrder,
  useMeSettings,
  useResolve,
  useSources,
} from './hooks';
import { useRecentSearches } from './recent';
import { holdsKind, isKind, type Kind, type Report, SourceShelf } from './SourceShelf';

const NO_REPORTS: Readonly<Record<string, Report>> = {};
const NO_LANGUAGES: string[] = [];

export default function SearchScreen() {
  const { t, tn, lang } = useT();
  const [params, setParams] = useSearchParams();
  const q = (params.get('q') ?? '').trim();
  const [draft, setDraft] = useState(q);
  const sources = useSources();
  const session = useSession();
  const { recent, add, remove, clear } = useRecentSearches(session.data?.profile?.id);
  const { chosen } = useDiscoverSources();
  const settings = useMeSettings();
  const resolve = useResolve();
  const fieldRef = useRef<HTMLInputElement>(null);
  const [choosing, setChoosing] = useState<{ listing: Listing; languages: string[] } | null>(null);
  const [picked, setPicked] = useState('');

  useEffect(() => setDraft(q), [q]);
  // every text search is remembered, wherever it came from (this field, the top bar, Back); a link is not one
  useEffect(() => {
    if (q && !isUrl(q)) add(q);
  }, [q, add]);
  // With a mouse and keyboard, an empty search is ready to type in; on touch that would throw up the keyboard.
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when the screen opens
  useEffect(() => {
    if (!q && window.matchMedia('(min-width: 1024px) and (pointer: fine)').matches)
      fieldRef.current?.focus({ preventScroll: true });
  }, []);

  const profileLanguages = settings.data?.content_languages ?? NO_LANGUAGES;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next = draft.trim();
    if (next) setParams({ q: next });
    else setParams({});
  };

  // "Paste a link": take a link from the clipboard when the browser allows it, else just put the cursor in the field
  const pasteLink = async () => {
    try {
      const text = (await navigator.clipboard.readText()).trim();
      if (isUrl(text)) {
        setDraft(text);
        setParams({ q: text });
        return;
      }
    } catch {
      // not allowed or no clipboard: fall through to focusing the field
    }
    fieldRef.current?.focus();
  };

  // `open` and `languageName` keep their identity: a shelf is drawn again only when its own source has news
  const { mutate } = resolve;
  const open = useCallback(
    (listing: Listing, fromLink = false) => {
      const languages = openLanguages(listing, profileLanguages);
      if (languages.length > 1) {
        setChoosing({ listing, languages });
        setPicked(languages[0] ?? '');
        return;
      }
      mutate({
        source_id: listing.source_id,
        source_key: listing.source_key,
        ...(languages[0] ? { language: languages[0] } : {}),
        // a pasted link opens by itself: replaced in the history, or Back would open it again and again
        ...(fromLink ? { replace: true } : {}),
      });
    },
    [profileLanguages, mutate],
  );

  const languageName = useMemo(() => {
    const names = new Intl.DisplayNames([lang], { type: 'language' });
    return (tag: string) => {
      try {
        return names.of(tag) ?? tag;
      } catch {
        return tag;
      }
    };
  }, [lang]);

  const ready = sources.data && settings.data;
  let visible: SourceInfo[] = [];
  let urlMiss = false;
  let linkOnly: SourceInfo[] = [];
  if (ready) {
    const order = sourceOrder(isArabicQuery(q) ? 'ar' : profileLanguages[0]);
    const rank = (id: string) => {
      const i = order.indexOf(id);
      return i < 0 ? order.length : i;
    };
    // A pasted link goes to every enabled source that can open a work; a text query only to those that search.
    const needs = q && isUrl(q) ? 'work' : 'search';
    visible = sources.data.items
      .filter((s) => s.enabled && s.capabilities.includes(needs))
      .sort((a, b) => rank(a.id) - rank(b.id));
    linkOnly = sources.data.items.filter(
      (s) => s.enabled && s.capabilities.includes('work') && !s.capabilities.includes('search'),
    );
    if (q && isUrl(q)) {
      const match = sourceForUrl(q, visible);
      urlMiss = match === null;
      visible = match ? [match] : [];
    }
  }

  // What each source has said, for the progress line, the closest matches and the order below.
  const [reported, setReported] = useState<{ q: string; by: Record<string, Report> }>({ q, by: {} });
  const reports = reported.q === q ? reported.by : NO_REPORTS;
  const onReport = useCallback(
    (id: string, report: Report) =>
      setReported((prev) => ({ q, by: { ...(prev.q === q ? prev.by : {}), [id]: report } })),
    [q],
  );
  const [filter, setFilter] = useState<{ q: string; kind: Kind }>({ q, kind: 'all' });
  const kind = filter.q === q ? filter.kind : 'all';

  const stateOf = (s: SourceInfo) => reports[s.id]?.state ?? 'loading';
  // Sources that answered come first: one site that is down must not push the results off the screen.
  const ordered = [
    ...visible.filter((s) => stateOf(s) !== 'failed'),
    ...visible.filter((s) => stateOf(s) === 'failed'),
  ];
  // Sites with nothing to show share one line at the end; with 30 sites, a block each buries the results.
  const empty = isUrl(q) ? [] : visible.filter((s) => stateOf(s) === 'empty');
  // the shelves on screen without scrolling: their covers are asked for at once
  const top = ordered.filter((s) => stateOf(s) !== 'empty').slice(0, 2);
  const answered = visible.filter((s) => stateOf(s) === 'found' || stateOf(s) === 'empty').length;
  const done = visible.length > 0 && visible.every((s) => stateOf(s) !== 'loading');

  const textSearch = Boolean(ready && q && !isUrl(q));
  const candidates: Hit[] = textSearch
    ? visible.flatMap((source) => (reports[source.id]?.items ?? []).map((listing) => ({ listing, source })))
    : [];
  const closest = useClosest(textSearch ? q : '', candidates, done);
  const hits = closest.hits.filter((hit) => isKind(hit.listing.content_type, kind));
  // offered only when the sites asked hold both comics and books, and known before any answers: nothing moves
  const kinds = visible.flatMap((s) => s.kinds);
  const bothKinds =
    !isUrl(q) && kinds.some((k) => isKind(k, 'comics')) && kinds.some((k) => isKind(k, 'books'));

  const browsable = new Set(chosen.map((s) => s.id));
  const search = (next: string) => setParams({ q: next });

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-4 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <PageHeader title={t('search.title')} account />
      <search className="sticky top-0 lg:top-(--header-h) z-(--layer-sticky) -mx-4 bg-bg px-4 py-2 md:-mx-5 md:px-5 lg:-mx-8 lg:px-8">
        <form onSubmit={submit} className="flex max-w-240 items-center gap-2">
          <SearchField
            ref={fieldRef}
            data-search-field=""
            className="flex-1"
            label={t('search.field')}
            placeholder={t('search.placeholder')}
            value={draft}
            onChange={setDraft}
            clearLabel={t('search.clear')}
            onClear={() => {
              setDraft('');
              setParams({});
              fieldRef.current?.focus();
            }}
          />
          {draft.trim() && draft.trim() !== q ? (
            <Button type="submit" variant="primary" className="min-h-12">
              {t('search.submit')}
            </Button>
          ) : null}
        </form>
      </search>

      {resolve.isError ? (
        <ErrorState
          error={resolve.error}
          vars={{
            source:
              sources.data?.items.find((s) => s.id === resolve.variables?.source_id)?.name ??
              t('errors.thisSource'),
          }}
        />
      ) : null}

      {sources.isError ? (
        <ErrorState error={sources.error} onRetry={() => sources.refetch()} />
      ) : settings.isError ? (
        <ErrorState error={settings.error} onRetry={() => settings.refetch()} />
      ) : !ready ? (
        <Pending>
          <div aria-hidden="true" className="flex flex-col gap-3">
            <Skeleton className="h-7 w-40" />
            <Skeleton className="h-20 w-full" />
          </div>
        </Pending>
      ) : !q ? (
        <EmptySearch
          recent={recent}
          onSearch={search}
          onRemove={(one) => {
            remove(one); // the button that was pressed goes away: the field takes the focus
            fieldRef.current?.focus();
          }}
          onClear={() => {
            clear();
            fieldRef.current?.focus();
          }}
          sources={visible}
          browsable={browsable}
          linkOnly={linkOnly}
          onPaste={pasteLink}
        />
      ) : urlMiss ? (
        <p role="alert" className="text-body">
          {t('search.url.unknown')}
        </p>
      ) : (
        <>
          {!isUrl(q) && visible.length > 1 ? (
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
              {bothKinds ? (
                <fieldset className="m-0 flex flex-wrap gap-2 border-0 p-0">
                  <legend className="sr-only">{t('search.type.label')}</legend>
                  {(['all', 'comics', 'books'] as const).map((value) => (
                    <Chip
                      key={value}
                      label={t(`search.type.${value}`)}
                      selected={kind === value}
                      onToggle={() => setFilter({ q, kind: value })}
                    />
                  ))}
                </fieldset>
              ) : null}
              <p className="text-small text-text-muted tabular-nums">
                {tn(done ? 'search.progress.done' : 'search.progress', visible.length, { answered })}
              </p>
              {/* said twice only: when it starts and when it ends, not at every site */}
              <p role="status" className="sr-only">
                {done
                  ? tn('search.progress.done', visible.length, { answered })
                  : tn('search.progress.start', visible.length)}
              </p>
            </div>
          ) : null}
          <div
            className={cx(
              visible.length > 1 && 'lg:grid lg:grid-cols-[12rem_minmax(0,1fr)] lg:items-start lg:gap-10',
            )}
          >
            {visible.length > 1 ? (
              <SourceIndex
                sources={ordered.filter(
                  (s) =>
                    holdsKind(s, kind) &&
                    stateOf(s) !== 'empty' &&
                    (stateOf(s) !== 'found' ||
                      kind === 'all' ||
                      reports[s.id]?.items.some((i) => isKind(i.content_type, kind))),
                )}
                reports={reports}
                kind={kind}
              />
            ) : null}
            <div className="flex min-w-0 flex-col gap-6 lg:gap-7">
              {textSearch && visible.length > 1 ? (
                <Closest hits={hits} waiting={closest.waiting} onOpen={open} />
              ) : null}
              {ordered.map((source) => (
                <SourceShelf
                  key={`${source.id}|${q}`}
                  source={source}
                  q={q}
                  langs={profileLanguages}
                  kind={kind}
                  languageName={languageName}
                  onOpen={open}
                  onReport={onReport}
                  autoOpen={isUrl(q)}
                  top={top.includes(source)}
                />
              ))}
              {empty.length > 0 ? (
                <NoResults q={q} sources={empty} hint={empty.length === visible.length} />
              ) : null}
            </div>
          </div>
        </>
      )}

      {ready && q && linkOnly.length > 0 && !isUrl(q) ? (
        <div className="flex flex-col items-start gap-3 border-t border-border pt-5">
          <LinkOnlyNote
            sources={linkOnly}
            list={new Intl.ListFormat(lang, { style: 'long', type: 'conjunction' })}
          />
          <Button icon={ClipboardPaste} onClick={pasteLink}>
            {t('search.linkOnly.paste')}
          </Button>
        </div>
      ) : null}

      <Sheet
        open={choosing !== null}
        onClose={() => setChoosing(null)}
        title={t('search.lang.title')}
        description={choosing ? t('search.lang.body', { title: choosing.listing.title }) : undefined}
      >
        <div role="radiogroup" aria-label={t('search.lang.label')} className="flex flex-col gap-1">
          {choosing?.languages.map((tag) => (
            // biome-ignore lint/a11y/useSemanticElements: a radio row that is a full-width target
            <button
              key={tag}
              type="button"
              role="radio"
              aria-checked={picked === tag}
              onClick={() => setPicked(tag)}
              className={cx(
                'flex min-h-11 items-center justify-between rounded-control border px-3 text-start',
                picked === tag ? 'border-text bg-surface-sunk font-medium' : 'border-border-strong',
              )}
            >
              {languageName(tag)}
            </button>
          ))}
        </div>
        <Button
          variant="primary"
          loading={resolve.isPending}
          onClick={() => {
            if (!choosing) return;
            resolve.mutate({
              source_id: choosing.listing.source_id,
              source_key: choosing.listing.source_key,
              language: picked,
            });
          }}
        >
          {t('search.lang.open')}
        </Button>
      </Sheet>
    </div>
  );
}

/** The sources of this search with their counts, beside the results on a desktop: a way to jump, and to see at a
 * glance which sites answered. */
function SourceIndex({
  sources,
  reports,
  kind,
}: {
  sources: SourceInfo[];
  reports: Readonly<Record<string, Report>>;
  kind: Kind;
}) {
  const { t, formatNumber } = useT();
  return (
    <nav
      aria-label={t('search.index.label')}
      className="sticky top-[calc(var(--header-h)+5rem)] hidden max-h-[calc(100dvh-var(--header-h)-6rem)] overflow-y-auto lg:block"
    >
      <ul className="m-0 flex list-none flex-col p-0">
        {sources.map((source) => {
          const report = reports[source.id];
          const state = report?.state ?? 'loading';
          return (
            <li key={source.id}>
              <a
                href={`#src-${source.id}`}
                onClick={(event) => {
                  event.preventDefault();
                  document
                    .getElementById(`src-${source.id}`)
                    ?.closest('section')
                    ?.scrollIntoView({ block: 'start' });
                }}
                className="flex min-h-11 items-center justify-between gap-3 rounded-control px-2 text-small text-text no-underline hover:bg-fill"
              >
                {/* wraps: cutting a name in two scripts on one line takes the start of its second part */}
                <span dir="auto" className="os-title line-clamp-2 min-w-0 py-1">
                  {source.name}
                </span>
                <span className="shrink-0 text-text-muted tabular-nums">
                  {state === 'loading'
                    ? '…'
                    : state === 'failed'
                      ? t('search.index.failed')
                      : formatNumber(report?.items.filter((i) => isKind(i.content_type, kind)).length ?? 0)}
                </span>
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** As many names as still read as one line; more than that is a count that opens to the names. */
const NAMES_IN_LINE = 3;

/** The sites that found nothing, in one line; the hint only when no site found anything. */
function NoResults({ q, sources, hint }: { q: string; sources: SourceInfo[]; hint: boolean }) {
  const { t, tn, lang } = useT();
  const list = new Intl.ListFormat(lang, { style: 'long', type: 'conjunction' });
  const names = list.format(sources.map((s) => `\u2068${s.name}\u2069`));
  return (
    <div className="flex max-w-prose flex-col gap-1 text-body text-text-muted">
      {sources.length > NAMES_IN_LINE ? (
        <details>
          <summary className="min-h-11 cursor-pointer py-2">
            {tn('search.none.count', sources.length, { q })}
          </summary>
          <p className="text-small">{names}</p>
        </details>
      ) : (
        <p>{t('search.none.sources', { q, sources: names })}</p>
      )}
      {hint ? <p>{t('search.none.hint')}</p> : null}
    </div>
  );
}
