import { useQueries } from '@tanstack/react-query';
import { ClipboardPaste, Search, X } from 'lucide-react';
import { type CSSProperties, type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { ApiError, api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Listing, SearchPage, SourceInfo } from '../../api/types';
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
  isUrl,
  openLanguages,
  sourceForUrl,
  sourceOrder,
  useMeSettings,
  useResolve,
  useSources,
} from './hooks';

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

  const open = (listing: Listing) => {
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
    const order = sourceOrder(profileLanguages[0]);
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

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('search.title')}</h1>
      <search className="sticky top-0 z-(--layer-sticky) -mx-4 bg-bg px-4 py-2 md:-mx-5 md:px-5">
        <form onSubmit={submit} className="flex flex-col gap-1">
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

      {resolve.isError ? <ErrorState error={resolve.error} /> : null}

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
        visible.map((source) => (
          <SourceSection
            key={`${source.id}|${q}`}
            source={source}
            q={q}
            langs={profileLanguages}
            languageName={languageName}
            onOpen={open}
            autoOpen={isUrl(q)}
          />
        ))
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

/** Sources that cannot search (WEBTOON, Tapas, arXiv in link-only mode): one line naming them and one way in. */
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

interface SectionProps {
  source: SourceInfo;
  q: string;
  langs: string[];
  languageName: (tag: string) => string;
  onOpen: (listing: Listing) => void;
  autoOpen: boolean;
}

/** One source: its own header, its own loading and error state, its own pages (DESIGN §7, UX-ERROR-005). */
function SourceSection({ source, q, langs, languageName, onOpen, autoOpen }: SectionProps) {
  const { t, tn } = useT();
  const [pages, setPages] = useState(1);
  const unavailable = source.status === 'unavailable';
  const queries = useQueries({
    queries: Array.from({ length: pages }, (_, i) => ({
      queryKey: keys.search(source.id, q, i + 1, langs),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        api.get<SearchPage>(`/api/sources/${source.id}/search`, {
          query: { q, page: i + 1, lang: langs },
          signal,
        }),
      enabled: !unavailable,
    })),
  });

  const first = queries[0];
  const last = queries[queries.length - 1];
  // --i restarts at 0 on every appended page, so "More" never re-staggers the rows already shown
  const rows = queries.flatMap((query) => (query.data?.items ?? []).map((item, i) => ({ item, i })));
  const items = rows.map((row) => row.item);
  const failure = queries.find((query) => query.isError)?.error ?? null;
  const loading = !unavailable && queries.some((query) => query.isPending);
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
      onOpen(only);
    }
  }, [autoOpen, only, onOpen]);

  const headingId = `src-${source.id}`;
  return (
    <section aria-labelledby={headingId} className="flex flex-col">
      <div className="flex items-baseline justify-between gap-3 border-b border-border pb-2">
        <h2 id={headingId} className="text-title-3 font-semibold">
          <bdi>{source.name}</bdi>
        </h2>
        <p aria-live="polite" className="text-small text-text-muted">
          {loading
            ? t('search.source.loading', { source: source.name })
            : failure || unavailable
              ? ''
              : tn('search.source.count', items.length)}
        </p>
      </div>

      {unavailable ? (
        <div className="flex flex-col gap-1 py-4">
          <p className="text-body">{t('search.source.unavailable', { source: source.name })}</p>
          {source.status_detail ? <p className="text-small text-text-muted">{source.status_detail}</p> : null}
        </div>
      ) : failure ? (
        <div className="py-4">
          <ErrorState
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
        <ul className="os-stagger m-0 list-none p-0">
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
                  <Cover coverId={item.cover_id} title={item.title} size="sm" className="os-lift os-press" />
                </span>
                <span className="flex min-w-0 flex-1 flex-col gap-1">
                  <span className="line-clamp-2 font-read text-lead font-medium">
                    <bdi>{item.title}</bdi>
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

      {hiddenByFilter > 0 && !failure && !unavailable && !loading ? (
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
