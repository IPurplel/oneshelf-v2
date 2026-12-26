import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Maximize, Minimize, Settings } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { Locator, PageList, ProfileSettings, Progress, ReaderContext } from '../../api/types';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { AnnotationsSheet } from '../annotations/AnnotationsSheet';
import type { Region } from '../annotations/anchors';
import { useAnnotationMutations, useUnitAnnotations } from '../annotations/annotationsApi';
import { AnnotationsButton, BookmarkToggle } from '../annotations/ReaderButtons';
import { RegionLayer } from '../annotations/RegionLayer';
import { ChromeIconButton } from './ChromeControls';
import { ConflictDialog } from './ConflictDialog';
import { type FitMode, keyAction, latinKey, pagedDirection, resolveFit, resolveMode } from './direction';
import { EndCard } from './EndCard';
import { PagedView } from './PagedView';
import { debugEnabled, measureFirstPage } from './perf';
import { BackToWork, BottomBar, TopBar } from './ReaderChrome';
import { InlineError, PreparingView, ReaderFrame, ReaderLoading } from './ReaderFrame';
import { fetchBook, fetchPages, isPreparing, readerContextQuery } from './readerApi';
import { Scrubber } from './Scrubber';
import { PagesSettingsSheet } from './SettingsSheet';
import { StripView } from './StripView';
import { buildSpreads, spreadAt } from './spreads';
import { sourceName, unitLabel } from './unitLabel';
import { useThrottledText } from './useAnnouncer';
import { useBookResource } from './useBookResource';
import { useChrome } from './useChrome';
import { toggleFullscreen, useFullscreen } from './useFullscreen';
import { useMediaQuery } from './useMediaQuery';
import { usePagePreloader } from './usePagePreloader';
import { useProgressSync } from './useProgressSync';
import { useReaderSettings } from './useReaderSettings';

type Pages = ProfileSettings['reader_pages'];
const DEFAULT_PAGES: Pages = { mode: 'auto', direction: 'auto', fit: 'auto', spread: 'auto' };
const FALLBACK_ASPECT = 2 / 3;
const NONE: never[] = [];

interface Start {
  index: number;
  /** how far down that page (0..1); a page of a long strip can be many screens tall */
  offset: number;
}

const TOP: Start = { index: 0, offset: 0 };

function restoredStart(progress: Progress | null | undefined, count: number): Start {
  const locator = progress?.locator;
  if (locator?.type !== 'pages') return TOP;
  // A finished chapter opens from the start; one being read again goes on from where the reader is.
  if (progress?.state === 'read' && (progress.fraction ?? 1) >= 1) return TOP;
  if (locator.page_index > count - 1) return { index: Math.max(0, count - 1), offset: 0 };
  return { index: Math.max(0, locator.page_index), offset: locator.offset ?? 0 };
}

/** Pages (manga, comics, PDF pages): loads E30, polls while a PDF is `preparing`, then shows the viewer. */
export function PagesReader({ ctx, at = null }: { ctx: ReaderContext; at?: Locator | null }) {
  const unitId = ctx.unit.id;
  const backTo = `/works/${ctx.work.id}`;
  const settings = useReaderSettings();
  const sync = useProgressSync(unitId, ctx.work.id);
  const pages = useBookResource(keys.pages(unitId), () => fetchPages(unitId));

  if (pages.isError) {
    return (
      <ReaderFrame backTo={backTo}>
        <InlineError error={pages.error} source={sourceName(ctx)} onRetry={() => void pages.refetch()} />
      </ReaderFrame>
    );
  }
  if (pages.isPending || !settings.settled) return <ReaderLoading backTo={backTo} />;
  if (isPreparing(pages.data)) return <PreparingView preparing={pages.data} backTo={backTo} />;
  return (
    <PagesViewer
      ctx={ctx}
      at={at}
      list={pages.data}
      stored={settings.settings?.reader_pages}
      patch={settings.patch}
      sync={sync}
    />
  );
}

interface ViewerProps {
  ctx: ReaderContext;
  at: Locator | null;
  list: PageList;
  stored: Pages | undefined;
  patch: ReturnType<typeof useReaderSettings>['patch'];
  sync: ReturnType<typeof useProgressSync>;
}

function PagesViewer({ ctx, at, list, stored, patch, sync }: ViewerProps) {
  const { t, dir: uiDir, formatNumber } = useT();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const count = list.pages.length;
  const pdf = ctx.page_source === 'pdf';
  const backTo = `/works/${ctx.work.id}`;
  const base = stored ?? DEFAULT_PAGES;
  const wide = useMediaQuery('(min-width: 1024px), (orientation: landscape)');
  const roomForTwo = useMediaQuery('(min-width: 1024px) and (min-aspect-ratio: 5/4)');
  const landscape = useMediaQuery('(orientation: landscape)');

  const [local, setLocal] = useState<Partial<Pages>>({});
  const [aspects, setAspects] = useState<ReadonlyMap<number, number>>(() => new Map());
  // The narrowest page known so far (server-reported or measured on load): a long strip opens as a strip
  // in `auto` mode even when the source did not label the work a webtoon.
  const narrowest = useMemo(() => {
    let min: number | null = null;
    for (const p of list.pages) if (p.aspect && (min === null || p.aspect < min)) min = p.aspect;
    for (const a of aspects.values()) if (a > 0 && (min === null || a < min)) min = a;
    return min;
  }, [list, aspects]);
  const mode = resolveMode(local.mode ?? base.mode, ctx.reading_direction, narrowest);
  const pagedDir = pagedDirection(local.direction ?? base.direction, ctx.reading_direction);
  const fit: FitMode = resolveFit(local.fit ?? base.fit, { pdf, wide });
  const layoutDir = mode === 'strip' ? uiDir : pagedDir;

  // `?at=` opens at a bookmark; it wins over the saved position, which is then left alone until the reader moves.
  const atIndex = at?.type === 'pages' ? Math.min(Math.max(0, at.page_index), Math.max(0, count - 1)) : null;
  const [index, setIndex] = useState(() => atIndex ?? restoredStart(sync.initial, count).index);
  const [stripStart, setStripStart] = useState<Start>(() =>
    atIndex === null ? restoredStart(sync.initial, count) : { index: atIndex, offset: 0 },
  );
  /** the place on the page now on screen, when that page is taller than the screen */
  const stripPlace = useRef<Start | null>(null);
  const [stripKey, setStripKey] = useState(0);
  const [endReached, setEndReached] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [firstShown, setFirstShown] = useState(false);
  const [firstMs, setFirstMs] = useState<number | null>(null);
  const [marked, setMarked] = useState(false);
  const [annOpen, setAnnOpen] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [notice, setNotice] = useState('');

  const pageUrls = useMemo(() => list.pages.map((p) => p.url), [list]);
  const preloader = usePagePreloader(pageUrls, Math.min(index, count - 1));
  const fullscreen = useFullscreen();
  const chrome = useChrome(settingsOpen || annOpen);
  const drawingRef = useRef(drawing);
  drawingRef.current = drawing;
  const indexRef = useRef(index);
  indexRef.current = index;
  const userMoved = useRef(false);
  const restored = useRef(sync.initial !== undefined || atIndex !== null);
  const measured = useRef(new Map<number, number>());
  const lastAspect = useRef(FALLBACK_ASPECT);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Two facing pages on a wide screen, as in a printed volume. Marking part of a page works on one page.
  const spreadPref = local.spread ?? base.spread;
  const paired =
    mode === 'paged' &&
    fit === 'height' &&
    !drawing &&
    (spreadPref === 'double' ? landscape : spreadPref === 'auto' && roomForTwo);
  const spreads = useMemo(
    () => (paired ? buildSpreads(count, (i) => (aspects.get(i) ?? list.pages[i]?.aspect ?? 0) > 1) : NONE),
    [paired, count, aspects, list],
  );
  const current = Math.min(index, count - 1);
  const [firstPage, lastPage] = spreadAt(spreads, current);
  const shownRef = useRef({ firstPage, lastPage, spreads });
  shownRef.current = { firstPage, lastPage, spreads };

  // Switching to the strip opens it at the page on screen.
  const [seenMode, setSeenMode] = useState(mode);
  if (mode !== seenMode) {
    setSeenMode(mode);
    if (mode === 'strip') {
      setIndex(Math.max(0, current));
      // a chapter found to be a strip only once its first page loads: still open it at the saved place on the page
      const saved = atIndex === null && !userMoved.current ? restoredStart(sync.initial, count) : TOP;
      setStripStart({ index: Math.max(0, current), offset: saved.index === current ? saved.offset : 0 });
      setStripKey((k) => k + 1);
      setEndReached(false);
    }
  }

  const showEnd = mode === 'paged' ? index >= count : endReached;
  // the bars would cover the end card on a phone held sideways, and it has its own way on and way back
  const hideChrome = chrome.hide;
  useEffect(() => {
    if (showEnd) hideChrome();
  }, [showEnd, hideChrome]);
  const lastLocator = useMemo(
    () => ({ type: 'pages' as const, page_index: Math.max(0, count - 1), page_count: count }),
    [count],
  );

  // Restore the saved page once E35 arrives, unless the reader has already moved.
  useEffect(() => {
    if (restored.current || sync.initial === undefined) return;
    restored.current = true;
    const target = restoredStart(sync.initial, count);
    if (userMoved.current || (target.index === 0 && target.offset === 0)) return;
    setIndex(target.index);
    setStripStart(target);
    setStripKey((k) => k + 1);
  }, [sync.initial, count]);

  const { save, flush } = sync;
  const saveOffset = useCallback(
    ({ index: page, offset }: Start) =>
      save(
        { type: 'pages', page_index: page, page_count: count, offset },
        Math.min(1, (page + offset) / count),
        'partial',
      ),
    [save, count],
  );
  // Save the position after the reader moves it (never on open: that would overwrite the saved page).
  useEffect(() => {
    if (!userMoved.current) return;
    if (showEnd) {
      save(lastLocator, 1, 'read');
      void flush();
      return;
    }
    const place = mode === 'strip' && stripPlace.current?.index === firstPage ? stripPlace.current : null;
    if (place) saveOffset(place);
    else save({ type: 'pages', page_index: firstPage, page_count: count }, (lastPage + 1) / count, 'partial');
  }, [firstPage, lastPage, showEnd, count, mode, lastLocator, save, saveOffset, flush]);

  // Next chapter: its context and pages are warmed cheaply once the end card shows (server-side warm).
  const nextId = ctx.next_unit_id;
  const nextCtx = useQuery({ ...readerContextQuery(nextId ?? ''), enabled: showEnd && nextId !== null });
  const nextKind = nextCtx.data?.kind;
  useEffect(() => {
    if (!nextId || !nextKind) return;
    if (nextKind === 'pages')
      void queryClient.prefetchQuery({
        queryKey: keys.pages(nextId),
        queryFn: () => fetchPages(nextId),
        staleTime: 60_000,
      });
    else if (nextKind === 'epub')
      void queryClient.prefetchQuery({
        queryKey: keys.book(nextId),
        queryFn: () => fetchBook(nextId),
        staleTime: 60_000,
      });
  }, [nextId, nextKind, queryClient]);

  const { adopt } = sync;
  const markRead = useMutation({
    mutationFn: () => api.post<Progress>(`/api/progress/units/${ctx.unit.id}/read`, { read: true }),
    onSuccess: (progress) => {
      setMarked(true);
      adopt(progress); // our own write, not another device's: no conflict on the next save
      queryClient.setQueryData(keys.progressUnit(ctx.unit.id), progress);
      void queryClient.invalidateQueries({ queryKey: keys.progressWork(ctx.work.id) });
      void queryClient.invalidateQueries({ queryKey: keys.continue });
      void queryClient.invalidateQueries({ queryKey: keys.shelfAll });
    },
  });

  const openUnit = useCallback(
    (id: string | null) => {
      if (id) navigate(`/read/${id}`, { replace: true });
    },
    [navigate],
  );

  const jump = useCallback((target: number, offset = 0) => {
    userMoved.current = true;
    setIndex(target);
    stripPlace.current = null;
    setStripStart({ index: target, offset });
    setStripKey((k) => k + 1);
    setEndReached(false); // back inside the chapter: its end card and "read" no longer describe the place
  }, []);

  const step = useCallback(
    (action: 'next' | 'prev') => {
      const i = indexRef.current;
      if (action === 'next') {
        if (i >= count) return openUnit(ctx.next_unit_id);
        userMoved.current = true;
        setIndex(shownRef.current.lastPage + 1);
      } else if (i > 0) {
        const before = i >= count ? count - 1 : shownRef.current.firstPage - 1;
        if (before < 0) return;
        userMoved.current = true;
        setIndex(spreadAt(shownRef.current.spreads, before)[0]);
      }
    },
    [count, ctx.next_unit_id, openUnit],
  );

  // Keys follow the work's direction (DESIGN §11). Controls and open dialogs keep their own keys.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest('input, select, textarea')) return;
      if (document.querySelector('dialog[open]')) return;
      const key = latinKey(event);
      if (key === 'f') {
        event.preventDefault();
        toggleFullscreen();
        return;
      }
      if (event.key === 'Escape' && drawingRef.current) {
        setDrawing(false);
        return;
      }
      if ((event.key === ' ' || event.key === 'Enter') && target?.closest('button, a')) return;
      const action = keyAction(key, event.shiftKey, pagedDir, mode);
      if (!action) return;
      event.preventDefault();
      const box = scrollRef.current;
      if (action === 'chrome') chrome.toggle();
      else if (action === 'next' || action === 'prev') step(action);
      else if (action === 'first') jump(0);
      else if (action === 'last') jump(count - 1);
      else if (box) {
        const screen = box.clientHeight - 64;
        const top =
          action === 'scroll-down'
            ? box.clientHeight * 0.1
            : action === 'scroll-up'
              ? -box.clientHeight * 0.1
              : action === 'screen-down'
                ? screen
                : -screen;
        box.scrollBy({ top });
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [pagedDir, mode, step, jump, count, chrome.toggle]);

  const onSettled = useCallback(
    (i: number, ok: boolean) => {
      preloader.settled(i);
      if (i === indexRef.current || mode === 'strip') {
        setFirstShown(true);
        const ms = measureFirstPage();
        if (ms !== null) setFirstMs(ms);
      }
      void ok;
    },
    [preloader, mode],
  );
  const onNatural = useCallback((i: number, aspect: number) => {
    measured.current.set(i, aspect);
    lastAspect.current = aspect;
    setAspects((prev) => (prev.get(i) === aspect ? prev : new Map(prev).set(i, aspect)));
  }, []);

  const onStripIndex = useCallback((i: number) => {
    userMoved.current = true;
    setIndex(i);
  }, []);

  const endReachedRef = useRef(endReached);
  endReachedRef.current = endReached;
  const onStripOffset = useCallback(
    (page: number, offset: number | null) => {
      stripPlace.current = offset === null ? null : { index: page, offset };
      // the page itself is saved by the effect above; this follows the reader down a tall one
      if (stripPlace.current === null || endReachedRef.current || page !== indexRef.current) return;
      userMoved.current = true;
      saveOffset(stripPlace.current);
    },
    [saveOffset],
  );

  // Mode and fit are profile preferences (stored, shown as stored, with Auto). Direction is a per-session override
  // only (DESIGN §11): it is never stored, so one mis-tagged comic cannot flip every other work.
  const changeSettings = (patch_: Partial<Pages>) => {
    setLocal((l) => ({ ...l, ...patch_ }));
    const { direction: _session, ...stored_ } = patch_;
    if (Object.keys(stored_).length > 0) patch({ reader_pages: stored_ });
  };

  const pageNumbers =
    lastPage > firstPage
      ? `${formatNumber(firstPage + 1)}–${formatNumber(lastPage + 1)}`
      : formatNumber(current + 1);
  const announce = useThrottledText(
    t('reader.page.announce', { n: pageNumbers, total: formatNumber(count) }),
  );

  // Bookmarks and highlights load only after the first page is on screen (P-6).
  const annotations = useUnitAnnotations(ctx.unit.id, firstShown);
  const mutations = useAnnotationMutations();
  const bookmarks = annotations.data?.bookmarks ?? NONE;
  const highlights = annotations.data?.highlights ?? NONE;
  const here = bookmarks.find(
    ({ locator }) =>
      locator.type === 'pages' && locator.page_index >= firstPage && locator.page_index <= lastPage,
  );
  const bookmarkBusy = mutations.createBookmark.isPending || mutations.deleteBookmark.isPending;
  const toggleBookmark = () => {
    if (bookmarkBusy) return;
    if (here) {
      mutations.deleteBookmark.mutate(here, {
        onSuccess: () => setNotice(t('annotations.announce.bookmarkRemoved')),
        onError: () => setAnnOpen(true), // the sheet says what went wrong
      });
    } else {
      mutations.createBookmark.mutate(
        { unitId: ctx.unit.id, locator: { type: 'pages', page_index: current, page_count: count } },
        {
          onSuccess: () => setNotice(t('annotations.announce.bookmarkAdded')),
          onError: () => setAnnOpen(true),
        },
      );
    }
  };
  const addRegion = (region: Region) =>
    mutations.createHighlight.mutate(
      {
        unitId: ctx.unit.id,
        anchor: { type: 'page_region', page_index: current, page_count: count, ...region },
      },
      {
        onSuccess: () => setNotice(t('annotations.announce.highlightAdded')),
        onError: () => setAnnOpen(true),
      },
    );
  const regionsOf = (i: number) =>
    highlights.flatMap((h) =>
      h.anchor.type === 'page_region' && h.anchor.page_index === i ? [h.anchor] : [],
    );
  const overlayFor = (i: number, aspect: number, drawingHere: boolean) => (
    <RegionLayer regions={regionsOf(i)} aspect={aspect} drawing={drawingHere} onDraw={addRegion} />
  );

  const nextLabel = nextCtx.data ? unitLabel(nextCtx.data.unit, t) : null;
  const endCard = (
    <EndCard
      work={ctx.work}
      trackId={ctx.track.id}
      source={sourceName(ctx)}
      title={
        pdf
          ? t('reader.end.titleBook')
          : t('reader.end.title', { chapter: ctx.unit.number ?? ctx.unit.title ?? '' })
      }
      nextLabel={nextLabel}
      onNext={ctx.next_unit_id ? () => openUnit(ctx.next_unit_id) : null}
      onMarkRead={() => markRead.mutate()}
      marked={marked}
      markPending={markRead.isPending}
      backTo={backTo}
      attribution={ctx.attribution}
      markError={markRead.isError ? markRead.error : null}
    />
  );

  const prevIcon = layoutDir === 'rtl' ? ChevronRight : ChevronLeft;
  const nextIcon = layoutDir === 'rtl' ? ChevronLeft : ChevronRight;
  const chapterLabel = pdf ? '' : unitLabel(ctx.unit, t);

  return (
    <div className="reader-ink fixed inset-0 overflow-hidden bg-reader-canvas text-reader-chrome-text">
      <button
        type="button"
        onClick={chrome.show}
        className="sr-only z-(--layer-reader-chrome) focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:rounded-control focus:bg-reader-chrome-bg focus:px-3 focus:py-2 focus:text-reader-chrome-text"
      >
        {t('reader.controls.show')}
      </button>
      <div
        className="absolute inset-0"
        onPointerMove={(event) => {
          if (event.pointerType === 'mouse' && !chrome.visible) chrome.show();
        }}
      >
        {mode === 'paged' ? (
          <PagedView
            source={sourceName(ctx)}
            pages={list.pages}
            index={index}
            pairWith={lastPage > firstPage && index < count ? [firstPage, lastPage] : null}
            dir={pagedDir}
            fit={fit}
            urlFor={preloader.urlFor}
            onSettled={onSettled}
            onRetry={preloader.retry}
            onAction={(action) => (action === 'chrome' ? chrome.toggle() : step(action))}
            endCard={endCard}
            fallbackAspect={lastAspect.current}
            onNatural={onNatural}
            drawing={drawing}
            renderOverlay={(i, aspect) => overlayFor(i, aspect, drawing)}
          />
        ) : (
          <StripView
            source={sourceName(ctx)}
            key={stripKey}
            pages={list.pages}
            startIndex={stripStart.index}
            startOffset={stripStart.offset}
            scrollRef={scrollRef}
            urlFor={preloader.urlFor}
            isLoaded={preloader.isLoaded}
            onSettled={onSettled}
            onRetry={preloader.retry}
            onIndex={onStripIndex}
            onOffset={onStripOffset}
            onChromeTap={chrome.toggle}
            onReachEnd={() => {
              userMoved.current = true;
              setEndReached(true);
            }}
            endCard={endReached ? endCard : null}
            measured={measured}
            dir={uiDir}
            wide={(local.fit ?? base.fit) === 'width'}
            renderOverlay={(i, aspect) => overlayFor(i, aspect, false)}
          />
        )}
      </div>

      <TopBar visible={chrome.visible} onActivity={chrome.touch}>
        <BackToWork to={backTo} title={ctx.work.title} chapter={chapterLabel} />
        {fullscreen.available ? (
          <ChromeIconButton
            label={t(fullscreen.on ? 'reader.fullscreen.exit' : 'reader.fullscreen.enter')}
            icon={fullscreen.on ? Minimize : Maximize}
            onClick={toggleFullscreen}
          />
        ) : null}
      </TopBar>

      {/* the thumb's half: where you are, the scrubber, then the tools. Chapters and scrubber run the work's way. */}
      <BottomBar visible={chrome.visible} onActivity={chrome.touch}>
        <p className="pt-2 text-center text-small tabular-nums">
          <bdi>{t('reader.page.alt', { n: pageNumbers, total: formatNumber(count) })}</bdi>
        </p>
        <div dir={layoutDir} className="flex px-2">
          <Scrubber
            value={current}
            count={count}
            dir={layoutDir}
            label={t('reader.page.scrubber')}
            valueText={t('reader.page.alt', { n: pageNumbers, total: formatNumber(count) })}
            onChange={jump}
          />
        </div>
        <div dir={layoutDir} className="flex items-stretch gap-1 pb-1">
          {ctx.prev_unit_id ? (
            <ChromeIconButton
              label={t('reader.chapter.prev')}
              caption={t('reader.chapter.prev')}
              icon={prevIcon}
              onClick={() => openUnit(ctx.prev_unit_id)}
            />
          ) : (
            <span className="flex-1" />
          )}
          <BookmarkToggle captioned set={here !== undefined} busy={bookmarkBusy} onToggle={toggleBookmark} />
          <AnnotationsButton captioned onClick={() => setAnnOpen(true)} />
          <ChromeIconButton
            label={t('reader.settings.open')}
            caption={t('reader.tool.settings')}
            icon={Settings}
            onClick={() => setSettingsOpen(true)}
          />
          {ctx.next_unit_id ? (
            <ChromeIconButton
              label={t('reader.chapter.next')}
              caption={t('reader.chapter.next')}
              icon={nextIcon}
              onClick={() => openUnit(ctx.next_unit_id)}
            />
          ) : (
            <span className="flex-1" />
          )}
        </div>
      </BottomBar>

      <div role="status" aria-live="polite" className="sr-only">
        {announce}
      </div>
      <div role="status" aria-live="polite" className="sr-only">
        {notice}
      </div>
      {drawing ? (
        <p className="pointer-events-none absolute inset-x-0 bottom-44 z-(--layer-reader-chrome) mx-auto w-fit max-w-[90%] rounded-control bg-reader-chrome-bg/94 px-3 py-2 text-small text-reader-chrome-text">
          {t('annotations.page.drawing')}
        </p>
      ) : null}
      {debugEnabled() && firstMs !== null ? (
        <p
          className={cx(
            'absolute bottom-1 start-1 rounded-control bg-reader-chrome-bg px-2 text-caption text-reader-chrome-muted',
          )}
        >
          {t('reader.debug.firstPage', { ms: formatNumber(firstMs) })}
        </p>
      ) : null}

      <PagesSettingsSheet
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        mode={local.mode ?? base.mode}
        strip={mode === 'strip'}
        direction={local.direction ?? base.direction}
        fit={local.fit ?? base.fit}
        spread={spreadPref}
        onChange={changeSettings}
      />
      <AnnotationsSheet
        open={annOpen}
        onClose={() => {
          setAnnOpen(false);
          if (mutations.error) mutations.reset();
        }}
        bookmarks={bookmarks}
        highlights={highlights}
        mutations={mutations}
        onJump={({ locator }) => {
          if (locator.type === 'pages') jump(Math.min(locator.page_index, count - 1));
        }}
        onHighlightPage={() => addRegion({ x: 0, y: 0, w: 1, h: 1 })}
        drawing={drawing}
        onToggleDraw={mode === 'paged' ? () => setDrawing((d) => !d) : undefined}
      />
      <ConflictDialog
        server={firstShown ? sync.conflict : null}
        onGo={() => {
          const server = sync.goThere();
          if (server?.locator?.type === 'pages') {
            const there = restoredStart({ ...server, state: 'partial' }, count);
            jump(there.index, there.offset);
          }
          userMoved.current = false;
        }}
        onStay={() => void sync.stayHere()}
      />
    </div>
  );
}
