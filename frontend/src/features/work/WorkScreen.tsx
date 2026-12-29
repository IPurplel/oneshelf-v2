import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowDownUp,
  BookmarkCheck,
  BookmarkPlus,
  Circle,
  CircleCheck,
  Ellipsis,
  Heart,
  Plus,
  RefreshCw,
} from 'lucide-react';
import { useEffect, useId, useMemo, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router';
import type { Track, Unit } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { IconButton } from '../../components/IconButton';
import { Menu } from '../../components/Menu';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { Stage, useCoverColour } from '../../components/Stage';
import { useT } from '../../i18n';
import type { Vars } from '../../i18n/translate';
import { cx } from '../../lib/cx';
import { sourceAttribution, sourceDisplayName, sourceRemoved } from '../../lib/sourceName';
import { useRequestDownload } from '../downloads/hooks';
import { FollowPanel, NewChapters } from '../follows/FollowPanel';
import { useWorkFollows } from '../follows/hooks';
import { WorkOrganiseSlot } from '../organise/WorkOrganiseSlot';
import { useMeSettings, useSources } from '../search/hooks';
import { useShelfActions, useShelfEntry } from '../shelf/hooks';
import { Pending } from '../shelf/Pending';
import { BookDetails } from './BookDetails';
import { ChapterList } from './ChapterList';
import { Description } from './Description';
import { DeleteUnitDialog, DownloadMenu, useWorkDownloads } from './downloads';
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
import { ListPreferences } from './ListPreferences';
import { warmUnit } from './prefetch';
import { StageAction } from './StageAction';
import { collapseUploads, groupNames, type UploadRow } from './uploads';

const BOOK_TYPES = ['book', 'novel', 'paper'];
/** The top of the page, shared with its skeleton so nothing moves when the work arrives. */
const STAGE_GRID =
  'grid grid-cols-[auto_minmax(0,1fr)] large-text:flex large-text:flex-col large-text:items-stretch items-start gap-x-4 gap-y-3 py-4 md:grid-rows-[auto_auto_1fr] md:gap-x-8 lg:gap-x-10 lg:py-7';
// the cap matters when the text is enlarged: the words beside the cover must keep their room
const STAGE_COVER = 'w-28 max-w-[30vw] large-text:max-w-[45vw] md:row-span-3 md:w-44 lg:w-52';

export default function WorkScreen() {
  const { workId = '' } = useParams();
  const { t, lang, formatDate, tn } = useT();
  const navigate = useNavigate();
  const titleId = useId();
  const follows = useWorkFollows(workId);
  const newIds = useMemo(
    () => new Set((follows.data?.tracks ?? []).flatMap((x) => x.new_unit_ids)),
    [follows.data],
  );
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

  const coverId = track?.cover_id ?? work.data?.cover_id ?? null;
  const colour = useCoverColour(coverId);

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

  if (work.isPending) return <StageSkeleton />;
  if (work.isError) {
    return (
      <Shell>
        <ErrorState className="max-w-prose pt-7" error={work.error} onRetry={() => work.refetch()} />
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
  const removed = isRemoved(track?.source_id);
  const bookUnit: Unit | undefined = list[0];
  const externalOnly = book && !target && bookUnit?.availability === 'external' && bookUnit.external_url;
  const stale = units.data?.refresh_error;
  const bookProgress = book && bookUnit ? progress.data?.units[bookUnit.id] : undefined;

  // how far the work is read, for the line along the stage's foot: a book by its own position, else chapters read
  const place = () => {
    if (book) {
      if (bookProgress?.state === 'read') return 1;
      return bookProgress?.state === 'partial' ? (bookProgress.fraction ?? 0) : 0;
    }
    const chapters = collapseUploads(list, preferred);
    const read = chapters.filter((r) =>
      [r.rep, ...r.others].some((u) => progress.data?.units[u.id]?.state === 'read'),
    ).length;
    const current = targetId ? progress.data?.units[targetId] : undefined;
    const part = current?.state === 'partial' ? (current.fraction ?? 0) : 0;
    return chapters.length ? Math.min(1, (read + part) / chapters.length) : 0;
  };
  const readSoFar = place();

  const primary = () => {
    if (!target) return null;
    const chapter = target.unit.number;
    const text = book
      ? bookProgress?.state === 'partial'
        ? t('work.continueUnit')
        : t('work.read')
      : target.started
        ? chapter
          ? t('work.continue', { chapter })
          : t('work.continueUnit')
        : // chapters read elsewhere (at the publisher, marked by hand): the work is not at its start, so name the chapter
          readSoFar > 0
          ? chapter
            ? t('work.readChapter', { chapter })
            : t('work.read')
          : t('work.start');
    return (
      <Button
        variant="primary"
        className="w-full md:w-auto md:min-w-60 md:self-start"
        onClick={() => navigate(`/read/${target.unit.id}`)}
      >
        {text}
      </Button>
    );
  };

  const many = tracks.length > 1;
  const multiSource = new Set(tracks.map((x) => x.source_id)).size > 1;
  const canAdd = !(tracks.length > 0 && tracks.every((x) => isRemoved(x.source_id)));
  const attribution = trackSource
    ? sourceAttribution(trackSource, t)
    : track
      ? sourceName(track.source_id)
      : null;
  const adults = data.content_rating === 'erotica' || data.content_rating === 'pornographic';
  const fileCount = tracks.reduce((n, x) => n + x.local_units, 0);
  const isImported = tracks.some((x) => x.source_id === 'local');

  const downloadMenu =
    // also when the list did not load: the saved files can still be deleted
    track && (units.data || units.isError) ? (
      <DownloadMenu
        track={track}
        workId={workId}
        downloads={downloads}
        fileCount={fileCount}
        isImported={isImported}
        sourceRemoved={removed}
        {...(book && bookUnit ? { single: bookUnit } : {})}
      />
    ) : null;

  const trackPicker = many ? (
    <div role="radiogroup" aria-label={t('work.track.label')} className="flex flex-wrap items-center gap-2">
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
              'os-press min-h-11 rounded-control px-3 text-small',
              selected ? 'bg-text font-medium text-bg' : 'bg-fill text-text hover:bg-fill-strong',
            )}
          >
            {multiSource ? (
              <>
                <bdi>{sourceName(x.source_id)}</bdi> <span className="ms-2">{languageName(x.language)}</span>
              </>
            ) : (
              languageName(x.language)
            )}
          </button>
        );
      })}
      {canAdd ? (
        <Button variant="quiet" icon={Plus} onClick={() => setAdding(true)}>
          {t('work.track.add')}
        </Button>
      ) : null}
    </div>
  ) : null;

  const moreItems =
    !many && canAdd && track
      ? [{ key: 'add', label: t('work.track.add'), onSelect: () => setAdding(true) }]
      : [];

  const copyState =
    book && bookUnit && bookUnit.local !== 'none'
      ? t(bookUnit.local === 'ready' ? 'work.local.ready' : 'work.local.unavailable')
      : null;
  const job = bookUnit ? downloads.jobsByUnit.get(bookUnit.id) : undefined;
  const copy =
    book &&
    (copyState ||
      job ||
      (bookUnit && downloads.allowed) ||
      downloads.policy === 'never' ||
      (downloads.isOwner && fileCount > 0)) ? (
      <>
        <span className="min-w-0 flex-1">
          {job
            ? t(`downloads.state.${job.state}` as 'downloads.state.queued')
            : (copyState ?? (downloads.policy === 'never' ? t('work.download.never') : null))}
        </span>
        {downloadMenu}
      </>
    ) : null;

  const sortButton =
    sorted.length > 1 ? (
      <Button
        variant="quiet"
        size="sm"
        icon={ArrowDownUp}
        className="-ms-3 pointer-coarse:-ms-4"
        onClick={() => setNewestFirst((v) => !v)}
      >
        {t(newestFirst ? 'work.sort.newest' : 'work.sort.oldest')}
      </Button>
    ) : null;

  // the end of the line above the chapters: what is set once, and the server's copies
  const listActions = (
    <>
      {hasGroups && !prefsPending ? (
        <ListPreferences
          groups={prefs.data?.groups ?? groups}
          preferred={preferred[0] ?? ''}
          onPrefer={(group) => savePrefs.mutate({ preferred_groups: group ? [group] : [] })}
          saving={savePrefs.isPending}
          saveError={savePrefs.error}
          showAll={showAll}
          {...(hasDuplicates || showAll ? { onShowAll: setShowAll } : {})}
        />
      ) : null}
      {downloadMenu}
    </>
  );

  // a very long title is set smaller, and keeps to four lines
  const titleSize =
    data.title.length > 40
      ? 'text-title-3 leading-9 lg:text-title-2 lg:leading-11' // the extra leading keeps a fifth line's marks out
      : data.title.length > 18
        ? 'text-title-2 lg:text-title-1'
        : 'text-title-1 lg:text-display';

  return (
    <>
      <Stage
        tint={coverId ? colour.tint : null}
        labelledBy={titleId}
        {...(readSoFar > 0 ? { place: { value: readSoFar, label: t('work.read.label') } } : {})}
      >
        {/* phone: the cover with the words beside it, then the way in. Wider: the cover, then everything beside it; on a
            wide desktop the description has a column of its own. */}
        <div
          className={cx(STAGE_GRID, description && 'xl:grid-cols-[auto_fit-content(36rem)_minmax(0,1fr)]')}
        >
          <div className={STAGE_COVER} style={{ viewTransitionName: 'os-cover' }}>
            <Cover coverId={coverId} title={data.title} size="lg" onImage={colour.onImage} />
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <h1
              id={titleId}
              dir="auto"
              className={cx('os-title line-clamp-4 text-balance font-title font-semibold', titleSize)}
            >
              {data.title}
            </h1>
            {data.original_title && data.original_title !== data.title ? (
              <p className="text-small text-text-muted">
                <span className="sr-only">{t('work.original')}: </span>
                <span dir="auto" className="os-title line-clamp-2">
                  {data.original_title}
                </span>
              </p>
            ) : null}
            {data.creator ? (
              <p dir="auto" className="os-title line-clamp-2 text-body lg:text-lead">
                {data.creator}
              </p>
            ) : null}
            <p className="flex flex-wrap gap-x-3 text-small text-text-muted">
              {attribution ? <bdi>{attribution}</bdi> : null}
              {/* a book says its language in its details */}
              {!book && !many && track ? <span>{languageName(track.language)}</span> : null}
              {!book && units.data && !awaitingAccess && list.length > 0 ? (
                <span>{tn('work.chapters.count', list.length)}</span>
              ) : null}
              {adults ? <span className="font-semibold text-text">{t('work.adults')}</span> : null}
              {bookProgress?.state === 'read' ? <span>{t('work.read.done')}</span> : null}
            </p>
          </div>
          <div className="col-span-2 flex min-w-0 flex-col gap-2 md:col-span-1 md:col-start-2 lg:gap-3">
            {removed ? (
              <p role="status" className="max-w-prose text-small">
                {t('work.sourceRemoved')}
              </p>
            ) : null}
            {externalOnly ? (
              <a
                href={bookUnit?.external_url as string}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex min-h-11 items-center justify-center rounded-control bg-accent px-4 text-body font-medium text-on-accent no-underline hover:bg-accent/90 md:self-start"
              >
                {t('work.openOn', { source: track ? sourceName(track.source_id) : '' })}
              </a>
            ) : (
              primary()
            )}
            <div className="grid grid-cols-[repeat(auto-fit,minmax(3.5rem,1fr))] items-start gap-1 md:max-w-lg lg:-ms-2 lg:flex lg:max-w-none lg:flex-wrap lg:items-center">
              <StageAction
                icon={onShelf ? BookmarkCheck : BookmarkPlus}
                marked
                aria-pressed={onShelf !== null}
                aria-busy={shelf.add.isPending || undefined}
                disabled={shelf.add.isPending}
                onClick={() => {
                  if (onShelf) setRemoving(true);
                  else
                    shelf.add.mutate(undefined, { onSuccess: () => toast.confirm(t('shelf.toast.added')) });
                }}
              >
                {onShelf ? t('work.onShelf') : t('work.addShelf')}
              </StageAction>
              {onShelf ? (
                <>
                  <StageAction
                    icon={Heart}
                    fillable
                    aria-pressed={onShelf.is_favorite}
                    onClick={() => shelf.patch.mutate({ is_favorite: !onShelf.is_favorite })}
                  >
                    {t('work.favorite')}
                  </StageAction>
                  <StageAction
                    icon={onShelf.completed_at !== null ? CircleCheck : Circle}
                    marked
                    aria-pressed={onShelf.completed_at !== null}
                    onClick={() => shelf.patch.mutate({ completed: onShelf.completed_at === null })}
                  >
                    {t('work.completed')}
                  </StageAction>
                </>
              ) : null}
              <FollowPanel workId={workId} />
              {moreItems.length > 0 ? (
                <Menu
                  items={moreItems}
                  trigger={(props) => (
                    <StageAction icon={Ellipsis} {...props}>
                      {t('work.options')}
                    </StageAction>
                  )}
                />
              ) : null}
            </div>
            {shelf.add.isError ? <ErrorState error={shelf.add.error} /> : null}
          </div>
          {description ? (
            <div className="col-span-2 min-w-0 md:col-span-1 md:col-start-2 xl:col-start-3 xl:row-span-3 xl:row-start-1">
              <Description key={data.id} text={description} />
            </div>
          ) : null}
        </div>
      </Stage>

      <Shell>
        <div className="flex flex-col gap-7 lg:grid lg:grid-cols-[minmax(0,1fr)_16rem] lg:items-start lg:gap-12 xl:grid-cols-[minmax(0,1fr)_18rem]">
          <div className="flex min-w-0 flex-col gap-6">
            <NewChapters workId={workId} />

            {book ? null : (
              <section aria-labelledby="work-chapters" className="flex flex-col">
                {/* refreshing belongs to the line that says how old the list is */}
                <div className="flex items-end gap-2 pb-1">
                  <div className="min-w-0">
                    <h2 id="work-chapters" className="text-title-3 font-semibold lg:text-title-2">
                      {t('work.chapters.title')}
                    </h2>
                    <p className="flex flex-wrap gap-x-3 text-caption text-text-muted">
                      {units.data?.catalog.fetched_at ? (
                        <span>
                          {t('work.catalog.updated', {
                            time: formatDate(units.data.catalog.fetched_at, 'relative'),
                          })}
                        </span>
                      ) : null}
                      {track && track.local_units > 0 ? (
                        <span>{tn('work.local.summary', track.local_units, { total: list.length })}</span>
                      ) : null}
                    </p>
                  </div>
                  {removed ? null : (
                    <IconButton
                      label={t('work.catalog.refresh')}
                      icon={RefreshCw}
                      disabled={refresh.isPending}
                      aria-busy={refresh.isPending || undefined}
                      tipAtEnd
                      onClick={() => refresh.mutate()}
                    />
                  )}
                </div>

                {trackPicker ? <div className="py-2">{trackPicker}</div> : null}
                {requestUnit.isError ? (
                  <ErrorState className="py-3" error={requestUnit.error} vars={trackVars} />
                ) : null}
                {hasGroups && prefs.isError ? (
                  <ErrorState className="py-3" error={prefs.error} onRetry={() => prefs.refetch()} />
                ) : null}
                {stale ? (
                  <p role="status" className="py-3 text-small text-warning">
                    {units.data?.catalog.fetched_at
                      ? t('work.catalog.stale', {
                          time: formatDate(units.data.catalog.fetched_at, 'relative'),
                        })
                      : t('work.catalog.staleNoTime')}
                  </p>
                ) : null}
                {refresh.isError ? (
                  <ErrorState className="py-3" error={refresh.error} vars={trackVars} />
                ) : null}

                {/* with no list to stand above, the server's copies can still be managed */}
                {units.isError ? <div className="flex justify-end">{listActions}</div> : null}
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
                    toolbar={sortButton}
                    actions={listActions}
                    {...(target?.started ? { currentId: target.unit.id } : {})}
                    newIds={newIds}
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
                {downloads.policy === 'never' ? (
                  <p className="pt-3 text-caption text-text-muted">{t('work.download.never')}</p>
                ) : null}
              </section>
            )}
            {book && units.isError ? (
              <ErrorState error={units.error} vars={trackVars} onRetry={() => units.refetch()} />
            ) : null}
            {book && !target && !externalOnly && !removed && units.isSuccess ? (
              <p className="text-body text-text-muted">{t('work.nothingToRead')}</p>
            ) : null}
            {book ? (
              <BookDetails
                work={data}
                track={track}
                unit={bookUnit}
                targetId={targetId}
                languages={track ? languageName(track.language) : ''}
                sourceName={track ? sourceName(track.source_id) : ''}
                copy={copy}
                picker={trackPicker}
              />
            ) : null}
          </div>
          <aside className="min-w-0">
            <WorkOrganiseSlot workId={data.id} />
          </aside>
        </div>
      </Shell>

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
    </>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-(--page-max) px-4 py-4 md:px-5 lg:px-8 lg:py-7">{children}</div>
  );
}

/** The stage's own shape while the work loads; the cover keeps the shared name, so a tapped cover grows into it. */
function StageSkeleton() {
  return (
    <Stage tint={null}>
      <div aria-hidden="true" className={STAGE_GRID}>
        <div className={STAGE_COVER} style={{ viewTransitionName: 'os-cover' }}>
          <Skeleton className="aspect-[2/3] w-full rounded-cover" />
        </div>
        <Pending>
          <div className="flex flex-col gap-3">
            <Skeleton className="h-10 w-full max-w-80" />
            <Skeleton className="h-5 w-1/2 max-w-48" />
          </div>
        </Pending>
        <div className="col-span-2 md:col-span-1 md:col-start-2">
          <Pending>
            <div className="flex flex-col gap-3">
              <Skeleton className="h-11 w-full md:w-60" />
              <Skeleton className="h-14 w-full md:w-96" />
            </div>
          </Pending>
        </div>
      </div>
    </Stage>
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
              {multiSource ? (
                <bdi className="ms-3 text-small text-text-muted">{sourceName(o.source_id)}</bdi>
              ) : null}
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
