import { useQueryClient } from '@tanstack/react-query';
import { ArrowDownUp, RefreshCw } from 'lucide-react';
import { useEffect, useId, useMemo, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router';
import type { Track, Unit } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import type { Vars } from '../../i18n/translate';
import { cx } from '../../lib/cx';
import { sourceAttribution, sourceDisplayName, sourceRemoved } from '../../lib/sourceName';
import { DESKTOP, useMediaQuery } from '../../lib/useMediaQuery';
import { useRequestDownload } from '../downloads/hooks';
import { FollowPanel, NewChapters } from '../follows/FollowPanel';
import { WorkOrganiseSlot } from '../organise/WorkOrganiseSlot';
import { useMeSettings, useSources } from '../search/hooks';
import { Switch } from '../settings/Switch';
import { useShelfActions, useShelfEntry } from '../shelf/hooks';
import { Pending } from '../shelf/Pending';
import { ChapterList } from './ChapterList';
import { DeleteUnitDialog, DownloadBar, useWorkDownloads } from './downloads';
import {
  pickTarget,
  useAddTrack,
  useAwaitingAccessChange,
  useMarkRead,
  useRefreshTrack,
  useSaveTrackPreferences,
  useTrackPreferences,
  useUnits,
  useWork,
  useWorkLanguages,
  useWorkProgress,
} from './hooks';
import { warmUnit } from './prefetch';
import { collapseUploads, groupNames, type UploadRow } from './uploads';

const BOOK_TYPES = ['book', 'novel', 'paper'];

export default function WorkScreen() {
  const { workId = '' } = useParams();
  const { t, lang, formatDate, tn } = useT();
  const navigate = useNavigate();
  const desktop = useMediaQuery(DESKTOP);
  const queryClient = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const work = useWork(workId);
  const sources = useSources();
  const settings = useMeSettings();
  const entry = useShelfEntry(workId);
  const shelf = useShelfActions(workId);
  const progress = useWorkProgress(workId);
  const markRead = useMarkRead(workId);

  const tracks = work.data?.tracks ?? [];
  const wanted = params.get('track');
  const track: Track | undefined = useMemo(() => {
    const byUrl = tracks.find((x) => x.id === wanted);
    if (byUrl) return byUrl;
    const first = settings.data?.content_languages[0];
    return tracks.find((x) => x.language === first) ?? tracks[0];
  }, [tracks, wanted, settings.data]);

  const units = useUnits(track?.id);
  const awaitingAccess = useAwaitingAccessChange(track?.source_id, units);
  const refresh = useRefreshTrack(track?.id ?? '', workId);
  const list = awaitingAccess ? [] : (units.data?.units ?? []);

  const downloads = useWorkDownloads(
    track,
    track ? sources.data?.items.find((x) => x.id === track.source_id) : undefined,
    list,
  );
  const requestUnit = useRequestDownload(track?.id ?? '');
  const [requesting, setRequesting] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Unit | null>(null);
  const [newestFirst, setNewestFirst] = useState(true);
  const [removing, setRemoving] = useState(false);
  const [adding, setAdding] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const groups = useMemo(() => groupNames(list), [list]);
  const hasGroups = groups.length >= 2;
  const prefs = useTrackPreferences(track?.id, hasGroups);
  const savePrefs = useSaveTrackPreferences(track?.id ?? '');
  const preferred = useMemo(() => prefs.data?.preferred_groups ?? [], [prefs.data]);
  // The picked upload depends on the preference: wait for it (one small request) rather than pick, warm and re-pick.
  const prefsPending = (hasGroups && prefs.isPending) || awaitingAccess;

  const sourceOf = (id: string) => sources.data?.items.find((s) => s.id === id);
  const isRemoved = (id: string | undefined) => sourceRemoved(id, sources.data?.items);
  const sourceName = (id: string) => sourceDisplayName(id, sourceOf(id), t, isRemoved(id));
  const names = new Intl.DisplayNames([lang], { type: 'language' });
  const languageName = (tag: string) => {
    try {
      return names.of(tag) ?? tag;
    } catch {
      return tag;
    }
  };

  const book =
    !!work.data &&
    list.length <= 1 &&
    (list[0]?.unit_type === 'one_shot' || BOOK_TYPES.includes(work.data.content_type));
  const target = useMemo(
    () => (prefsPending ? null : pickTarget(list, progress.data, preferred)),
    [list, progress.data, preferred, prefsPending],
  );
  const targetId = target?.unit.id;
  useEffect(() => {
    if (targetId && progress.isSuccess) warmUnit(queryClient, targetId);
  }, [targetId, progress.isSuccess, queryClient]);

  const onShelf = entry.data?.entry ?? null;

  if (work.isPending) {
    return (
      <Shell>
        <Pending>
          <div aria-hidden="true" className="flex gap-4">
            <Skeleton className="aspect-[2/3] w-28" />
            <div className="flex flex-1 flex-col gap-3">
              <Skeleton className="h-10 w-3/4" />
              <Skeleton className="h-5 w-1/3" />
            </div>
          </div>
        </Pending>
      </Shell>
    );
  }
  if (work.isError) {
    return (
      <Shell>
        <ErrorState error={work.error} onRetry={() => work.refetch()} />
      </Shell>
    );
  }
  const data = work.data;
  const trackVars: Vars = track ? { source: sourceName(track.source_id) } : {};
  const trackSource = track ? sourceOf(track.source_id) : undefined;
  const rows: UploadRow[] = showAll
    ? list.map((u) => ({ rep: u, others: [] }))
    : collapseUploads(list, preferred);
  const hasDuplicates =
    rows.some((r) => r.others.length > 0) || (showAll && list.length > collapseUploads(list, []).length);
  const sorted = [...rows].sort((a, b) =>
    newestFirst ? b.rep.order - a.rep.order : a.rep.order - b.rep.order,
  );
  const description = data.description ?? '';

  const primary = () => {
    if (!target) return null;
    const chapter = target.unit.number;
    const text = book
      ? t('work.read')
      : target.started
        ? chapter
          ? t('work.continue', { chapter })
          : t('work.continueUnit')
        : t('work.start');
    return (
      <Button
        variant="primary"
        className="w-full lg:w-auto lg:min-w-60 lg:self-start"
        onClick={() => navigate(`/read/${target.unit.id}`)}
      >
        {text}
      </Button>
    );
  };
  const bookUnit: Unit | undefined = list[0];
  const externalOnly = book && !target && bookUnit?.availability === 'external' && bookUnit.external_url;

  const stale = units.data?.refresh_error;

  const removed = isRemoved(track?.source_id);
  const removedNote = removed ? (
    <p role="status" className="max-w-prose text-body text-text-muted">
      {t('work.sourceRemoved')}
    </p>
  ) : null;
  const actions = (
    <div className="flex flex-col gap-3">
      {externalOnly ? (
        <a
          href={bookUnit?.external_url as string}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center justify-center rounded-control bg-accent px-4 text-body font-medium text-on-accent no-underline hover:bg-accent/90"
        >
          {t('work.openOn', { source: track ? sourceName(track.source_id) : '' })}
        </a>
      ) : (
        primary()
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          size="md"
          aria-pressed={onShelf !== null}
          loading={shelf.add.isPending}
          onClick={() => {
            if (onShelf) setRemoving(true);
            else shelf.add.mutate(undefined, { onSuccess: () => toast.confirm(t('shelf.toast.added')) });
          }}
        >
          {onShelf ? t('work.onShelf') : t('work.addShelf')}
        </Button>
        {onShelf ? (
          <>
            <Button
              variant="secondary"
              aria-pressed={onShelf.is_favorite}
              onClick={() => shelf.patch.mutate({ is_favorite: !onShelf.is_favorite })}
            >
              {t('work.favorite')}
            </Button>
            <Button
              variant="secondary"
              aria-pressed={onShelf.completed_at !== null}
              onClick={() => shelf.patch.mutate({ completed: onShelf.completed_at === null })}
            >
              {t('work.completed')}
            </Button>
          </>
        ) : null}
      </div>
      {shelf.add.isError ? <ErrorState error={shelf.add.error} /> : null}
    </div>
  );
  const trackPicker = (
    <div className="flex flex-col gap-2">
      <p id="work-tracks" className="text-small font-medium">
        {t('work.track.label')}
      </p>
      <div role="radiogroup" aria-labelledby="work-tracks" className="flex flex-wrap gap-2">
        {tracks.map((x) => {
          const selected = x.id === track?.id;
          return (
            // biome-ignore lint/a11y/useSemanticElements: chips behave as a radio group
            <button
              key={x.id}
              type="button"
              role="radio"
              aria-checked={selected}
              onClick={() => setParams({ track: x.id }, { replace: true })}
              className={cx(
                'min-h-11 rounded-control border px-3 text-small',
                selected ? 'border-text bg-surface-sunk font-medium' : 'border-border-strong',
              )}
            >
              <bdi>{sourceName(x.source_id)}</bdi> · {languageName(x.language)}
            </button>
          );
        })}
        {tracks.length > 0 && tracks.every((x) => isRemoved(x.source_id)) ? null : (
          <Button variant="quiet" onClick={() => setAdding(true)}>
            {t('work.track.add')}
          </Button>
        )}
      </div>
    </div>
  );
  const attribution = trackSource ? (
    <p className="text-caption text-text-muted">
      <bdi>{sourceAttribution(trackSource, t)}</bdi>
    </p>
  ) : null;
  const about = description ? (
    <div className="flex max-w-prose flex-col items-start gap-1">
      <p dir="auto" className={cx('text-body', expanded ? '' : 'line-clamp-4')}>
        {description}
      </p>
      {description.length > 180 ? (
        <Button variant="quiet" size="sm" onClick={() => setExpanded((v) => !v)} aria-expanded={expanded}>
          {t(expanded ? 'work.description.less' : 'work.description.more')}
        </Button>
      ) : null}
    </div>
  ) : null;
  const cover = <Cover coverId={track?.cover_id ?? data.cover_id} title={data.title} size="lg" />;

  return (
    <Shell>
      {/* Desktop: the cover and what belongs to it stay beside a full-width page; the title, what it is about and
          the way in come first. Phones keep one column, with the chapters close to the top. */}
      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[17.5rem_minmax(0,1fr)] lg:items-start lg:gap-12">
        <aside className="flex flex-col gap-4 lg:sticky lg:top-[calc(var(--header-h)+1.5rem)] lg:-m-1 lg:max-h-[calc(100dvh-var(--header-h)-3rem)] lg:overflow-y-auto lg:p-1">
          {desktop ? (
            <>
              <div style={{ viewTransitionName: 'os-cover' }}>{cover}</div>
              {attribution}
            </>
          ) : (
            <>
              <div className="flex gap-4">
                <div className="w-28 shrink-0" style={{ viewTransitionName: 'os-cover' }}>
                  {cover}
                </div>
                <div className="flex min-w-0 flex-col gap-2">
                  <Title data={data} />
                </div>
              </div>
              {removedNote}
              {actions}
              <FollowPanel workId={workId} />
              {trackPicker}
              {attribution}
            </>
          )}
          <WorkOrganiseSlot workId={data.id} />
        </aside>

        <div className="flex min-w-0 flex-col gap-6">
          {desktop ? (
            <div className="flex flex-col gap-2">
              <Title data={data} />
            </div>
          ) : null}
          {desktop ? removedNote : null}
          {about}
          {desktop ? (
            <>
              {actions}
              <div className="grid grid-cols-[repeat(auto-fit,minmax(20rem,1fr))] items-start gap-6">
                {trackPicker}
                <FollowPanel workId={workId} />
              </div>
            </>
          ) : null}

          <NewChapters workId={workId} />

          {book ? null : (
            <section aria-labelledby="work-chapters" className="flex flex-col">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
                <div>
                  <h2 id="work-chapters" className="text-title-3 font-semibold">
                    {t('work.chapters.title')}
                  </h2>
                  {units.data ? (
                    <p className="text-small text-text-muted">
                      {tn('work.chapters.count', list.length)}
                      {units.data.catalog.fetched_at
                        ? ` · ${t('work.catalog.updated', { time: formatDate(units.data.catalog.fetched_at, 'relative') })}`
                        : ''}
                    </p>
                  ) : null}
                </div>
                <div className="flex gap-1">
                  <Button
                    variant="quiet"
                    size="sm"
                    icon={ArrowDownUp}
                    onClick={() => setNewestFirst((v) => !v)}
                  >
                    {t(newestFirst ? 'work.sort.oldest' : 'work.sort.newest')}
                  </Button>
                  {removed ? null : (
                    <Button
                      variant="quiet"
                      size="sm"
                      icon={RefreshCw}
                      loading={refresh.isPending}
                      onClick={() => refresh.mutate()}
                    >
                      {t('work.catalog.refresh')}
                    </Button>
                  )}
                </div>
              </div>

              {track ? (
                <DownloadBar
                  track={track}
                  workId={workId}
                  downloads={downloads}
                  fileCount={tracks.reduce((n, x) => n + x.local_units, 0)}
                  isImported={tracks.some((x) => x.source_id === 'local')}
                  sourceRemoved={removed}
                />
              ) : null}
              {track && track.local_units > 0 ? (
                <p className="py-2 text-small text-text-muted">
                  {tn('work.local.summary', track.local_units, { total: list.length })}
                </p>
              ) : null}
              {requestUnit.isError ? (
                <ErrorState className="py-3" error={requestUnit.error} vars={trackVars} />
              ) : null}

              {hasGroups && !prefsPending ? (
                <div className="flex flex-col gap-3 border-b border-border py-3">
                  <div className="flex flex-col gap-1">
                    <label htmlFor="work-preferred-group" className="text-small font-medium">
                      {t('work.group.label')}
                    </label>
                    <select
                      id="work-preferred-group"
                      value={preferred[0] ?? ''}
                      disabled={savePrefs.isPending}
                      onChange={(event) =>
                        savePrefs.mutate({ preferred_groups: event.target.value ? [event.target.value] : [] })
                      }
                      className="min-h-11 w-full max-w-80 rounded-control border border-border-strong bg-surface-sunk px-3"
                    >
                      <option value="">{t('work.group.none')}</option>
                      {(prefs.data?.groups ?? groups).map((g) => (
                        <option key={g} value={g} dir="auto">
                          {g}
                        </option>
                      ))}
                    </select>
                    <p className="text-caption text-text-muted">{t('work.group.help')}</p>
                  </div>
                  {hasDuplicates || showAll ? (
                    <Switch label={t('work.uploads.all')} checked={showAll} onChange={setShowAll} />
                  ) : null}
                  {prefs.isError ? <ErrorState error={prefs.error} onRetry={() => prefs.refetch()} /> : null}
                  {savePrefs.isError ? <ErrorState error={savePrefs.error} /> : null}
                </div>
              ) : null}

              {stale ? (
                <p role="status" className="py-3 text-small text-warning">
                  {units.data?.catalog.fetched_at
                    ? t('work.catalog.stale', { time: formatDate(units.data.catalog.fetched_at, 'relative') })
                    : t('work.catalog.staleNoTime')}
                </p>
              ) : null}
              {refresh.isError ? (
                <ErrorState className="py-3" error={refresh.error} vars={trackVars} />
              ) : null}

              {awaitingAccess ? (
                <p role="status" className="py-4 text-body text-text-muted">
                  {t('work.access.updating')}
                </p>
              ) : (units.isPending && track) || prefsPending ? (
                <Pending>
                  <div aria-hidden="true" className="flex flex-col">
                    {[0, 1, 2, 3].map((i) => (
                      <Skeleton key={i} className="my-1 h-12 w-full" />
                    ))}
                  </div>
                </Pending>
              ) : units.isError ? (
                <ErrorState
                  className="py-4"
                  error={units.error}
                  vars={trackVars}
                  onRetry={() => units.refetch()}
                />
              ) : sorted.length === 0 ? (
                <p className="py-4 text-body text-text-muted">{t('work.chapters.empty')}</p>
              ) : (
                <ChapterList
                  rows={sorted}
                  progress={progress.data}
                  onMark={(u, read) => markRead.mutate({ unitId: u.id, read })}
                  downloads={{
                    state: downloads,
                    pending: requesting,
                    onDelete: setDeleting,
                    onDownload: (u) => {
                      setRequesting(u.id);
                      requestUnit.mutate({ unit_ids: [u.id] }, { onSettled: () => setRequesting(null) });
                    },
                  }}
                />
              )}

              {units.data?.catalog.refreshing ? (
                <p aria-live="polite" className="py-3 text-small text-text-muted">
                  {t('work.catalog.loadingOlder', { n: list.length })}
                </p>
              ) : null}
              {markRead.isError ? <ErrorState className="py-3" error={markRead.error} /> : null}
            </section>
          )}
          {book && units.isError ? (
            <ErrorState error={units.error} vars={trackVars} onRetry={() => units.refetch()} />
          ) : null}
          {book && !target && !externalOnly && !removed && units.isSuccess ? (
            <p className="text-body text-text-muted">{t('work.nothingToRead')}</p>
          ) : null}
        </div>
      </div>

      <Dialog open={removing} onClose={() => setRemoving(false)} title={t('shelf.remove.title')}>
        <p className="text-body">{t('shelf.remove.confirm', { title: data.title })}</p>
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={() => setRemoving(false)}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={shelf.remove.isPending}
            onClick={() =>
              shelf.remove.mutate(undefined, {
                onSuccess: () => {
                  setRemoving(false);
                  toast.confirm(t('shelf.toast.removed'));
                },
              })
            }
          >
            {t('shelf.remove.action')}
          </Button>
        </div>
      </Dialog>

      {track ? (
        <DeleteUnitDialog
          unit={deleting}
          unitLabel={
            deleting
              ? (deleting.title ?? (deleting.number ? t('work.chapter', { n: deleting.number }) : data.title))
              : ''
          }
          trackId={track.id}
          workId={workId}
          isImported={track.source_id === 'local'}
          sourceRemoved={removed}
          lastFile={track.local_units <= 1}
          onClose={() => setDeleting(null)}
        />
      ) : null}

      <AddLanguage
        open={adding}
        onClose={() => setAdding(false)}
        workId={workId}
        tracks={tracks}
        languageName={languageName}
        sourceName={sourceName}
      />
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-(--page-max) px-4 py-6 md:px-5 lg:px-8 lg:py-7">{children}</div>
  );
}

function Title({ data }: { data: { title: string; original_title: string | null; creator: string | null } }) {
  const { t } = useT();
  return (
    <>
      <h1 className="font-read text-title-1 font-semibold">
        <bdi>{data.title}</bdi>
      </h1>
      {data.original_title && data.original_title !== data.title ? (
        <p className="text-small text-text-muted">
          <span className="sr-only">{t('work.original')}: </span>
          <bdi>{data.original_title}</bdi>
        </p>
      ) : null}
      {data.creator ? (
        <p className="text-body">
          <bdi>{data.creator}</bdi>
        </p>
      ) : null}
    </>
  );
}

function AddLanguage({
  open,
  onClose,
  workId,
  tracks,
  languageName,
  sourceName,
}: {
  open: boolean;
  onClose: () => void;
  workId: string;
  tracks: Track[];
  languageName: (tag: string) => string;
  sourceName: (id: string) => string;
}) {
  const { t } = useT();
  const languages = useWorkLanguages(workId, open);
  const add = useAddTrack(workId);
  const [picked, setPicked] = useState<string | null>(null);
  const groupId = useId();
  const options = (languages.data?.items ?? []).flatMap((item) =>
    item.languages
      .filter((l) => !tracks.some((x) => x.source_id === item.source_id && x.language === l))
      .map((l) => ({ key: `${item.source_id}|${l}`, source_id: item.source_id, language: l })),
  );
  const multiSource = new Set(options.map((o) => o.source_id)).size > 1;
  return (
    <Sheet open={open} onClose={onClose} title={t('work.track.add.title')}>
      {languages.isError ? (
        <ErrorState error={languages.error} onRetry={() => languages.refetch()} />
      ) : languages.isPending ? (
        <Skeleton className="h-11 w-full" />
      ) : options.length === 0 ? (
        <p className="text-body text-text-muted">{t('work.track.add.empty')}</p>
      ) : (
        <div
          role="radiogroup"
          aria-label={t('work.track.add.title')}
          id={groupId}
          className="flex flex-col gap-1"
        >
          {options.map((o) => (
            // biome-ignore lint/a11y/useSemanticElements: radio rows as full-width targets
            <button
              key={o.key}
              type="button"
              role="radio"
              aria-checked={picked === o.key}
              onClick={() => setPicked(o.key)}
              className={cx(
                'min-h-11 rounded-control border px-3 text-start',
                picked === o.key ? 'border-text bg-surface-sunk font-medium' : 'border-border-strong',
              )}
            >
              {languageName(o.language)}
              {multiSource ? ` · ${sourceName(o.source_id)}` : ''}
            </button>
          ))}
        </div>
      )}
      {add.isError ? (
        <ErrorState
          error={add.error}
          vars={add.variables ? { source: sourceName(add.variables.source_id) } : {}}
        />
      ) : null}
      <Button
        variant="primary"
        disabled={!picked}
        loading={add.isPending}
        onClick={() => {
          const choice = options.find((o) => o.key === picked);
          if (!choice) return;
          add.mutate({ source_id: choice.source_id, language: choice.language }, { onSuccess: onClose });
        }}
      >
        {t('work.track.add.action')}
      </Button>
    </Sheet>
  );
}
