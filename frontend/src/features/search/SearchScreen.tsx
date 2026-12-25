import { useQueries } from '@tanstack/react-query';
import { ClipboardPaste, Search, X } from 'lucide-react';
import { type CSSProperties, type FormEvent, useCallback, useEffect, useId, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { ApiError } from '../../api/client';
import { keys } from '../../api/keys';
import { fetchSearch } from '../../api/multiSource';
import type { Listing, SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { ErrorState } from '../../components/ErrorState';
import { IconButton } from '../../components/IconButton';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { Pending } from '../shelf/Pending';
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

/** What a source has said so far: still searching, no answer, nothing at all, or how many results. */
type Answer = 'loading' | 'failed' | 'empty' | number;
type Answers = Readonly<Record<string, Answer>>;
const NO_ANSWERS: Answers = {};

export default function SearchScreen() {
  const { t, lang } = useT();
  const [params, setParams] = useSearchParams();
  const q = (params.get('q') ?? '').trim();
  const [draft, setDraft] = useState(q);
  const fieldId = useId();
  const sources = useSources();
  const settings = useMeSettings();
  const resolve = useResolve();
  const fieldRef = useRef<HTMLInputElement>(null);
  const [choosing, setChoosing] = useState<{ listing: Listing; languages: string[] } | null>(null);
  const [picked, setPicked] = useState('');

  useEffect(() => setDraft(q), [q]);
  // With a mouse and keyboard, an empty search is ready to type in; on touch that would throw up the keyboard.
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when the screen opens
  useEffect(() => {
    if (!q && window.matchMedia('(min-width: 1024px) and (pointer: fine)').matches)
      fieldRef.current?.focus({ preventScroll: true });
  }, []);

  const profileLanguages = settings.data?.content_languages ?? [];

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

  const open = (listing: Listing, fromLink = false) => {
    const languages = openLanguages(listing, profileLanguages);
    if (languages.length > 1) {
      setChoosing({ listing, languages });
      setPicked(languages[0] ?? '');
      return;
    }
    resolve.mutate({
      source_id: listing.source_id,
      source_key: listing.source_key,
      ...(languages[0] ? { language: languages[0] } : {}),
      // a pasted link opens by itself: replaced in the history, or Back would open it again and again
      ...(fromLink ? { replace: true } : {}),
    });
  };

  const names = new Intl.DisplayNames([lang], { type: 'language' });
  const languageName = (tag: string) => {
    try {
      return names.of(tag) ?? tag;
    } catch {
      return tag;
    }
  };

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

  // Sources that answered come first: one site that is down must not push the results off the screen.
  const [answered, setAnswered] = useState<{ q: string; by: Answers }>({ q, by: {} });
  const answers = answered.q === q ? answered.by : NO_ANSWERS;
  const onAnswer = useCallback(
    (id: string, answer: Answer) =>
      setAnswered((prev) => ({ q, by: { ...(prev.q === q ? prev.by : {}), [id]: answer } })),
    [q],
  );
  const failed = (s: SourceInfo) => answers[s.id] === 'failed';
  const ordered = [...visible.filter((s) => !failed(s)), ...visible.filter(failed)];
  // Sites with nothing to show share one line at the end; with 30 sites, a block each buries the results.
  const empty = isUrl(q) ? [] : visible.filter((s) => answers[s.id] === 'empty');

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('search.title')}</h1>
      <search className="sticky top-0 lg:top-(--header-h) z-(--layer-sticky) -mx-4 bg-bg px-4 py-2 md:-mx-5 md:px-5 lg:-mx-8 lg:px-8">
        <form onSubmit={submit} className="flex max-w-240 flex-col gap-1">
          <label htmlFor={fieldId} className="text-small font-medium">
            {t('search.field')}
          </label>
          <div className="flex items-start gap-2">
            <div className="relative min-w-0 flex-1">
              <span className="pointer-events-none absolute inset-y-0 start-3 flex items-center text-text-muted">
                <Search aria-hidden="true" size={20} strokeWidth={1.75} />
              </span>
              <input
                id={fieldId}
                data-search-field
                ref={fieldRef}
                type="text"
                inputMode="search"
                enterKeyHint="search"
                autoComplete="off"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                className="min-h-11 w-full rounded-control border border-border-strong bg-surface-sunk ps-10 pe-11"
              />
              {draft ? (
                <span className="absolute inset-y-0 end-0 flex items-center">
                  <IconButton
                    label={t('search.clear')}
                    icon={X}
                    onClick={() => {
                      setDraft('');
                      setParams({});
                    }}
                  />
                </span>
              ) : null}
            </div>
            <Button type="submit" variant="primary">
              {t('search.submit')}
            </Button>
          </div>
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

      {!q ? (
        <p className="max-w-prose text-body text-text-muted">{t('search.hint')}</p>
      ) : sources.isError ? (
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
      ) : urlMiss ? (
        <p role="alert" className="text-body">
          {t('search.url.unknown')}
        </p>
      ) : (
        <div className="lg:grid lg:grid-cols-[14rem_minmax(0,1fr)] lg:items-start lg:gap-10">
          <SourceIndex sources={ordered.filter((s) => !empty.includes(s))} answers={answers} />
          <div className="flex min-w-0 flex-col gap-5 lg:gap-7">
            {ordered.map((source) => (
              <SourceSection
                key={`${source.id}|${q}`}
                source={source}
                q={q}
                langs={profileLanguages}
                languageName={languageName}
                onOpen={open}
                onAnswer={onAnswer}
                autoOpen={isUrl(q)}
              />
            ))}
            {empty.length > 0 ? (
              <NoResults q={q} sources={empty} hint={empty.length === visible.length} />
            ) : null}
          </div>
        </div>
      )}

      {ready && linkOnly.length > 0 && !isUrl(q) ? (
        <LinkOnlySources sources={linkOnly} onPaste={pasteLink} />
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
 * glance which sites answered. On phones the section headers already say it. */
function SourceIndex({ sources, answers }: { sources: SourceInfo[]; answers: Answers }) {
  const { t, formatNumber } = useT();
  if (sources.length < 2) return <div className="hidden lg:block" />;
  return (
    <nav
      aria-label={t('search.index.label')}
      className="sticky top-[calc(var(--header-h)+7rem)] hidden lg:block"
    >
      <ul className="m-0 flex list-none flex-col p-0">
        {sources.map((source) => {
          const answer = answers[source.id] ?? 'loading';
          return (
            <li key={source.id} className="border-b border-border">
              <a
                href={`#src-${source.id}`}
                onClick={(event) => {
                  event.preventDefault();
                  document
                    .getElementById(`src-${source.id}`)
                    ?.parentElement?.scrollIntoView({ block: 'start' });
                }}
                className="flex min-h-11 items-center justify-between gap-3 text-small text-text no-underline hover:bg-surface-sunk"
              >
                <bdi className="min-w-0 truncate">{source.name}</bdi>
                <span className="shrink-0 text-text-muted tabular-nums">
                  {answer === 'loading'
                    ? '…'
                    : answer === 'failed'
                      ? t('search.index.failed')
                      : formatNumber(answer === 'empty' ? 0 : answer)}
                </span>
              </a>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** Sources that cannot search (WEBTOON, Tapas): one line naming them and one way in. */
function LinkOnlySources({ sources, onPaste }: { sources: SourceInfo[]; onPaste: () => void }) {
  const { t, tn, lang } = useT();
  const list = new Intl.ListFormat(lang, { style: 'long', type: 'conjunction' });
  return (
    <div className="flex flex-col gap-3 border-t border-border pt-5">
      <p className="max-w-prose text-body text-text-muted">
        {tn('search.linkOnly.note', sources.length, {
          sources: list.format(sources.map((s) => `\u2068${s.name}\u2069`)),
        })}
      </p>
      <Button variant="secondary" icon={ClipboardPaste} className="w-fit" onClick={onPaste}>
        {t('search.linkOnly.paste')}
      </Button>
    </div>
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

interface SectionProps {
  source: SourceInfo;
  q: string;
  langs: string[];
  languageName: (tag: string) => string;
  onOpen: (listing: Listing, fromLink?: boolean) => void;
  onAnswer: (sourceId: string, answer: Answer) => void;
  autoOpen: boolean;
}

/** One source: its own header, its own loading and error state, its own pages (DESIGN §7, UX-ERROR-005). */
function SourceSection({ source, q, langs, languageName, onOpen, onAnswer, autoOpen }: SectionProps) {
  const { t, tn } = useT();
  const [pages, setPages] = useState(1);
  const queries = useQueries({
    queries: Array.from({ length: pages }, (_, i) => ({
      queryKey: keys.search(source.id, q, i + 1, langs),
      queryFn: ({ signal }: { signal: AbortSignal }) => fetchSearch(source.id, q, i + 1, langs, signal),
    })),
  });

  const first = queries[0];
  const last = queries[queries.length - 1];
  // --i restarts at 0 on every appended page, so "More" never re-staggers the rows already shown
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

  // Hidden results or a further page are something to say, so such a source keeps its own section.
  const nothing = items.length === 0 && hiddenByFilter === 0 && nextPage === null;
  const answer: Answer =
    failure && items.length === 0
      ? 'failed'
      : loading && items.length === 0
        ? 'loading'
        : nothing
          ? 'empty'
          : items.length;
  useEffect(() => onAnswer(source.id, answer), [onAnswer, source.id, answer]);

  const headingId = `src-${source.id}`;
  if (answer === 'empty' && !autoOpen) return null; // named in the one line of NoResults
  return (
    <section aria-labelledby={headingId} className="flex scroll-mt-28 flex-col">
      <div className="flex items-baseline justify-between gap-3 border-b border-border pb-2">
        <h2 id={headingId} className="text-title-3 font-semibold">
          <bdi>{source.name}</bdi>
        </h2>
        <p aria-live="polite" className="text-small text-text-muted">
          {loading
            ? t('search.source.loading', { source: source.name })
            : answer === 'failed'
              ? ''
              : tn('search.source.count', items.length)}
        </p>
      </div>

      {failure && items.length === 0 ? (
        <div className="py-4">
          <ErrorState
            className="sm:flex-row sm:items-center sm:justify-between"
            error={failure}
            vars={{ source: source.name }}
            {...(waitFor === null ? { onRetry: refetchFailed } : {})}
          />
        </div>
      ) : loading && items.length === 0 ? (
        <Pending>
          <div aria-hidden="true" className="flex flex-col">
            {[0, 1].map((i) => (
              <div key={i} className="flex gap-3 border-b border-border py-3">
                <Skeleton className="h-20 w-14" />
                <div className="flex flex-1 flex-col gap-2 pt-1">
                  <Skeleton className="h-5 w-2/3" />
                  <Skeleton className="h-4 w-1/3" />
                </div>
              </div>
            ))}
          </div>
        </Pending>
      ) : items.length === 0 ? (
        <p className="py-4 text-body text-text-muted">{t('search.none', { q, source: source.name })}</p>
      ) : (
        <ul className="os-stagger m-0 list-none p-0 lg:grid lg:grid-cols-[repeat(auto-fill,minmax(22rem,1fr))] lg:gap-x-8">
          {rows.map(({ item, i }) => (
            <li
              key={`${item.source_id}:${item.source_key}`}
              className="border-b border-border"
              style={{ '--i': i } as CSSProperties}
            >
              <button
                type="button"
                aria-label={t('search.row.open', { title: item.title })}
                onClick={() => onOpen(item)}
                className="flex min-h-20 w-full items-start gap-3 py-3 text-start transition-colors duration-(--dur-fast) ease-standard hover:bg-surface-sunk"
              >
                <span aria-hidden="true">
                  <Cover
                    coverId={item.cover_id}
                    title={item.title}
                    size="sm"
                    className="os-lift os-press lg:w-20"
                  />
                </span>
                <span className="flex min-w-0 flex-1 flex-col gap-1">
                  <span dir="auto" className="os-title line-clamp-2 font-read text-lead font-medium">
                    {item.title}
                  </span>
                  {item.creator ? (
                    <span className="text-small text-text-muted">
                      <bdi>{item.creator}</bdi>
                    </span>
                  ) : null}
                  {item.languages.length > 0 ? (
                    <span className="mt-1 flex flex-wrap gap-1">
                      {item.languages.slice(0, 6).map((tag) => (
                        <span
                          key={tag}
                          className="rounded-control border border-border-strong px-2 text-caption text-text-muted"
                        >
                          {languageName(tag)}
                        </span>
                      ))}
                    </span>
                  ) : null}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {failure && items.length > 0 ? (
        <div className="py-4">
          <ErrorState
            className="sm:flex-row sm:items-center sm:justify-between"
            error={failure}
            vars={{ source: source.name }}
            {...(waitFor === null ? { onRetry: refetchFailed } : {})}
          />
        </div>
      ) : null}

      {hiddenByFilter > 0 && !failure && !loading ? (
        <p className="pt-3 text-small text-text-muted">{t('search.filtered')}</p>
      ) : null}

      {nextPage !== null && !failure ? (
        <div className="pt-3">
          <Button variant="secondary" loading={loading} onClick={() => setPages(nextPage)}>
            {t('search.more', { source: source.name })}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
