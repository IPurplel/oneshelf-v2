import { ChevronLeft, ChevronRight, List, Settings } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  BookManifest,
  EpubTextAnchor,
  Locator,
  ProfileSettings,
  Progress,
  ReaderContext,
} from '../../api/types';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { AnnotationsSheet } from '../annotations/AnnotationsSheet';
import { anchorFromRange, applyHighlights } from '../annotations/anchors';
import { useAnnotationMutations, useUnitAnnotations } from '../annotations/annotationsApi';
import { EPUB_BOOKMARK_TOLERANCE, HIGHLIGHT_QUOTE_MAX_CHARS } from '../annotations/constants';
import { AnnotationsButton, BookmarkToggle } from '../annotations/ReaderButtons';
import { NoteSheet, SelectionBar } from '../annotations/SelectionBar';
import { ChapterFrame } from './ChapterFrame';
import { ChromeIconButton, ChromeStepButton } from './ChromeControls';
import { ConflictDialog } from './ConflictDialog';
import { buildReadingCss } from './epubCss';
import { clampIndex, fractionOf, parseInternalHref, progressionOf, scrollTopFor } from './epubMath';
import { BackToWork, BottomBar, PlaceRow, ToolRow, TopBar } from './ReaderChrome';
import { InlineError, PreparingView, ReaderFrame, ReaderLoading } from './ReaderFrame';
import { fetchBook, isPreparing } from './readerApi';
import { ReaderLine } from './Scrubber';
import { BookSettingsSheet } from './SettingsSheet';
import { sourceName } from './unitLabel';
import { useBookResource } from './useBookResource';
import { useChrome } from './useChrome';
import { useProgressSync } from './useProgressSync';
import { useReaderSettings } from './useReaderSettings';

const NONE: never[] = [];
/** one arrow-key step, as browsers scroll */
const KEY_SCROLL_PX = 40;
type Book = ProfileSettings['reader_book'];
const DEFAULT_BOOK: Book = {
  theme: 'light',
  font: 'serif',
  font_scale: 1,
  line_height: 1.6,
  measure: 'normal',
};

/** The frame is a separate document: copy the parent's @font-face rules so the reading faces apply inside it. */
function collectFontFaces(): string {
  const out: string[] = [];
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      for (const rule of Array.from(sheet.cssRules))
        if (rule instanceof CSSFontFaceRule) out.push(rule.cssText);
    } catch {
      // cross-origin sheet: nothing to copy
    }
  }
  return out.join('\n');
}

/** after the open section is shown, before the next one is loaded behind it */
const AHEAD_DELAY_MS = 350;
/** a longer next section waits without being laid out: that is one long task, and the reader is reading */
export const AHEAD_LAYOUT_MAX_CHARS = 60_000;
/** what laying out one Arabic letter costs, in letters of other scripts (measured, rounded up) */
const ARABIC_LAYOUT_COST = 5;
/** goes by the text itself: a book may be marked with another language, or mix two */
function quickToLayOut(doc: Document) {
  const text = doc.body?.textContent ?? '';
  if (text.length > AHEAD_LAYOUT_MAX_CHARS) return false;
  const arabic = text.replace(/[^\u0600-\u06ff]+/g, '').length;
  return text.length + arabic * (ARABIC_LAYOUT_COST - 1) <= AHEAD_LAYOUT_MAX_CHARS;
}
/** a slider being dragged changes the style many times: the section out of sight takes only the last one */
const AHEAD_STYLE_MS = 300;

/** `saveData` exists in Chromium only; elsewhere the next section (one, mostly text) is always loaded. */
const savesData = () => (navigator as { connection?: { saveData?: boolean } }).connection?.saveData === true;

/** The frame shows whatever the server sent, also a problem JSON. */
const isChapter = (doc: Document | null | undefined): doc is Document =>
  !!doc && (!doc.contentType || doc.contentType.includes('html'));

/** px from the top or bottom edge where the mouse brings the reader's bars up */
const CHROME_EDGE = 56;

function restoredLocator(progress: Progress | null | undefined) {
  const locator = progress?.locator;
  if (locator?.type !== 'epub') return null;
  // `read` is sticky and set from 97% on: only a book actually finished starts over
  if (progress?.state === 'read' && (progress.fraction ?? 1) >= 1) return null;
  return locator;
}

export function EpubReader({ ctx, at = null }: { ctx: ReaderContext; at?: Locator | null }) {
  const unitId = ctx.unit.id;
  const backTo = `/works/${ctx.work.id}`;
  const settings = useReaderSettings();
  const sync = useProgressSync(unitId, ctx.work.id);
  const book = useBookResource(keys.book(unitId), () => fetchBook(unitId));
  if (book.isError)
    return (
      <ReaderFrame backTo={backTo}>
        <InlineError error={book.error} source={sourceName(ctx)} onRetry={() => void book.refetch()} />
      </ReaderFrame>
    );
  if (book.isPending || !settings.settled) return <ReaderLoading backTo={backTo} />;
  if (isPreparing(book.data)) return <PreparingView preparing={book.data} backTo={backTo} />;
  return (
    <EpubViewer
      ctx={ctx}
      at={at}
      manifest={book.data}
      stored={settings.settings?.reader_book}
      patch={settings.patch}
      sync={sync}
    />
  );
}

interface ViewerProps {
  ctx: ReaderContext;
  at: Locator | null;
  manifest: BookManifest;
  stored: Book | undefined;
  patch: ReturnType<typeof useReaderSettings>['patch'];
  sync: ReturnType<typeof useProgressSync>;
}

function EpubViewer({ ctx, at, manifest, stored, patch, sync }: ViewerProps) {
  const { t, formatNumber } = useT();
  const count = manifest.spine.length;
  const backTo = `/works/${ctx.work.id}`;
  const rtl = manifest.direction === 'rtl';
  const arabic = rtl || /^ar/i.test(manifest.language ?? '');

  const [local, setLocal] = useState<Partial<Book>>({});
  const book: Book = { ...DEFAULT_BOOK, ...stored, ...local };
  // `?at=` opens at a bookmark; it wins over the saved position.
  const atLocator = at?.type === 'epub' ? at : null;
  const [spine, setSpine] = useState(() =>
    clampIndex(atLocator?.spine_index ?? restoredLocator(sync.initial)?.spine_index ?? 0, count),
  );
  const [progression, setProgression] = useState(
    () => Math.round((atLocator?.progression ?? restoredLocator(sync.initial)?.progression ?? 0) * 100) / 100,
  );
  const [annOpen, setAnnOpen] = useState(false);
  const [noteFor, setNoteFor] = useState<EpubTextAnchor | null>(null);
  const [selected, setSelected] = useState<{ top: number; tooLong?: boolean } | null>(null);
  const [docVersion, setDocVersion] = useState(0);
  const [unplaced, setUnplaced] = useState<ReadonlySet<string>>(new Set());
  const [notice, setNotice] = useState('');
  const pendingHighlight = useRef<string | null>(null);
  const [tocOpen, setTocOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [firstShown, setFirstShown] = useState(false);
  /** the section on screen was answered with an error instead of its text */
  const [frameError, setFrameError] = useState<{ url: string; error: unknown } | null>(null);
  const [frameTry, setFrameTry] = useState(0);
  const frameRetried = useRef<string | null>(null);
  const failed = frameError !== null && frameError.url === manifest.spine[spine]?.url;
  // on an error the bars stay: they are the way back and to the other chapters
  const chrome = useChrome(tocOpen || settingsOpen || annOpen || noteFor !== null || failed);
  const { show: showChrome } = chrome;
  useEffect(() => {
    if (failed) showChrome();
  }, [failed, showChrome]);

  const frames = useRef(new Map<number, HTMLIFrameElement>());
  /** the section whose text is on screen, and the one loaded behind it: at most the next, never more */
  const [shown, setShown] = useState<number | null>(null);
  const [ahead, setAhead] = useState<{ index: number; laidOut: boolean } | null>(null);
  /** documents loaded out of sight, ready to be shown */
  const ready = useRef(new WeakSet<Document>());
  const wrapper = useRef<HTMLDivElement>(null);
  const docRef = useRef<Document | null>(null);
  /** ends the listeners and timers of that document: it has one set of them, and none once it is left */
  const stopListening = useRef(() => {});
  const restored = useRef(sync.initial !== undefined || atLocator !== null);
  const userMoved = useRef(false);
  const quiet = useRef(true);
  const spineRef = useRef(spine);
  spineRef.current = spine;
  const quietTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  /** ignore the scroll events of our own programmatic scrolling for a moment */
  const settleQuiet = useCallback(() => {
    if (quietTimer.current) clearTimeout(quietTimer.current);
    quietTimer.current = setTimeout(() => {
      quiet.current = false;
    }, 120);
  }, []);
  /** the loaded section that fits on one screen, so it never scrolls */
  const [fits, setFits] = useState<number | null>(null);
  const target = useRef<{ progression: number; fragment: string | null }>({
    progression: atLocator?.progression ?? restoredLocator(sync.initial)?.progression ?? 0,
    fragment: null,
  });
  const { save } = sync;

  const writeProgress = useCallback(
    (spineIndex: number, at_: number) => {
      const last = spineIndex >= count - 1 && at_ >= 0.98;
      const locator: Locator = {
        type: 'epub',
        spine_index: spineIndex,
        progression: at_,
        spine_count: count,
      };
      setProgression(Math.round(at_ * 100) / 100);
      save(locator, last ? 1 : fractionOf(spineIndex, at_, count), last ? 'read' : 'partial');
    },
    [count, save],
  );

  const readingCss = useCallback(() => {
    const host = wrapper.current;
    if (!host) return null;
    const own = getComputedStyle(host);
    const root = getComputedStyle(document.documentElement);
    return buildReadingCss({
      scale: book.font_scale,
      lineHeight: book.line_height,
      font: book.font,
      rtl: arabic,
      measure: book.measure,
      dark: book.theme === 'dark',
      colors: {
        bg: own.getPropertyValue('--color-reading-bg').trim(),
        text: own.getPropertyValue('--color-reading-text').trim(),
        muted: own.getPropertyValue('--color-reading-muted').trim(),
        link: own.getPropertyValue('--color-reading-link').trim(),
      },
      fonts: {
        read: root.getPropertyValue('--font-read').trim(),
        ui: root.getPropertyValue('--font-ui').trim(),
      },
      fontFaces: collectFontFaces(),
    });
  }, [book.font_scale, book.line_height, book.font, book.measure, book.theme, arabic]);

  /** Direction, language and reading style, without touching what already is as it should be (each costs a layout). */
  const setUp = useCallback(
    (doc: Document) => {
      if (!isChapter(doc)) return;
      const root = doc.documentElement;
      if (root.dir !== manifest.direction) root.dir = manifest.direction;
      if (manifest.language && root.lang !== manifest.language) root.lang = manifest.language;
      const css = readingCss();
      if (css === null) return;
      let style = doc.getElementById('os-reading');
      if (!style) {
        style = doc.createElement('style');
        style.id = 'os-reading';
        (doc.head ?? root).appendChild(style);
      }
      if (style.textContent !== css) style.textContent = css;
    },
    [readingCss, manifest.direction, manifest.language],
  );

  const applyStyle = useCallback(() => {
    const doc = docRef.current;
    const css = readingCss();
    const style = doc?.getElementById('os-reading');
    if (!doc || css === null || !style || style.textContent === css) return;
    // a reflow keeps the pixel offset, not the place in the text
    const el = doc.scrollingElement ?? doc.documentElement;
    const height = () => doc.documentElement.clientHeight;
    const before = progressionOf(el.scrollTop, el.scrollHeight, height());
    quiet.current = true;
    style.textContent = css;
    el.scrollTop = scrollTopFor(before, el.scrollHeight, height());
    settleQuiet();
  }, [readingCss, settleQuiet]);

  // Re-style the open document when a setting or the theme changes.
  useEffect(() => {
    applyStyle();
    const timer = setTimeout(() => {
      for (const { contentDocument: doc } of frames.current.values())
        if (doc && doc !== docRef.current && ready.current.has(doc)) setUp(doc);
    }, AHEAD_STYLE_MS);
    return () => clearTimeout(timer);
  }, [applyStyle, setUp]);

  const goToSpine = useCallback(
    (index: number, fragment: string | null = null) => {
      const next = clampIndex(index, count);
      userMoved.current = true;
      target.current = { progression: 0, fragment };
      if (next === spineRef.current) {
        const doc = docRef.current;
        if (doc && fragment) doc.getElementById(fragment)?.scrollIntoView();
        else doc?.scrollingElement?.scrollTo({ top: 0 });
        return;
      }
      setSpine(next);
      writeProgress(next, 0);
    },
    [count, writeProgress],
  );

  const scrollToMark = useCallback((id: string): boolean => {
    const doc = docRef.current;
    const mark = doc?.querySelector(`mark[data-os-highlight="${id}"]`);
    const el = doc?.scrollingElement;
    if (!doc || !mark || !el) return false;
    mark.scrollIntoView({ block: 'center' });
    target.current = {
      progression: progressionOf(el.scrollTop, el.scrollHeight, doc.documentElement.clientHeight),
      fragment: null,
    };
    return true;
  }, []);

  const goToLocator = useCallback(
    (locator: Extract<Locator, { type: 'epub' }>, highlightId?: string) => {
      const next = clampIndex(locator.spine_index, count);
      userMoved.current = true;
      target.current = { progression: locator.progression, fragment: null };
      if (next === spineRef.current) {
        const doc = docRef.current;
        const el = doc?.scrollingElement;
        if (highlightId && scrollToMark(highlightId)) return;
        if (doc && el)
          el.scrollTop = scrollTopFor(locator.progression, el.scrollHeight, doc.documentElement.clientHeight);
        return;
      }
      pendingHighlight.current = highlightId ?? null;
      setSpine(next);
      writeProgress(next, locator.progression);
    },
    [count, writeProgress, scrollToMark],
  );

  // Bookmarks and highlights load only after the first page is on screen (P-6).
  const annotations = useUnitAnnotations(ctx.unit.id, firstShown);
  const mutations = useAnnotationMutations();
  const bookmarks = annotations.data?.bookmarks ?? NONE;
  const highlights = annotations.data?.highlights ?? NONE;
  const here = bookmarks.find(
    (b) =>
      b.locator.type === 'epub' &&
      b.locator.spine_index === spine &&
      Math.abs(b.locator.progression - progression) <= EPUB_BOOKMARK_TOLERANCE,
  );
  const bookmarkBusy = mutations.createBookmark.isPending || mutations.deleteBookmark.isPending;
  const toggleBookmark = () => {
    if (bookmarkBusy) return;
    if (here) {
      mutations.deleteBookmark.mutate(here, {
        onSuccess: () => setNotice(t('annotations.announce.bookmarkRemoved')),
        onError: () => setAnnOpen(true),
      });
      return;
    }
    mutations.createBookmark.mutate(
      {
        unitId: ctx.unit.id,
        locator: { type: 'epub', spine_index: spine, progression, spine_count: count },
      },
      {
        onSuccess: () => setNotice(t('annotations.announce.bookmarkAdded')),
        onError: () => setAnnOpen(true), // the sheet says what went wrong
      },
    );
  };

  const sanitizerVersion = manifest.sanitizer_version;
  const spineHighlights = useMemo(
    () =>
      highlights.flatMap((h) =>
        h.anchor.type === 'epub_text' && h.anchor.spine_index === spine
          ? [{ id: h.id, anchor: h.anchor }]
          : [],
      ),
    [highlights, spine],
  );

  // Draw this section's highlights as <mark>s (re-anchoring by quote when offsets no longer match).
  // biome-ignore lint/correctness/useExhaustiveDependencies: docVersion marks a freshly loaded frame; the theme colours are read from the wrapper
  useEffect(() => {
    const doc = docRef.current;
    const host = wrapper.current;
    if (!doc || !host || !firstShown) return;
    const own = getComputedStyle(host);
    let style = doc.getElementById('os-highlights');
    if (!style) {
      style = doc.createElement('style');
      style.id = 'os-highlights';
      (doc.head ?? doc.documentElement).appendChild(style);
    }
    style.textContent = `mark[data-os-highlight]{background:${own.getPropertyValue('--color-reading-highlight').trim()};color:inherit;text-decoration:underline;text-decoration-color:${own.getPropertyValue('--color-reading-muted').trim()};text-decoration-thickness:1px;text-underline-offset:3px}`;
    const placed = applyHighlights(doc, spineHighlights, sanitizerVersion);
    const missing = [...placed].filter(([, v]) => v === 'unplaced').map(([id]) => id);
    setUnplaced((old) =>
      old.size === missing.length && missing.every((id) => old.has(id)) ? old : new Set(missing),
    );
    if (pendingHighlight.current && scrollToMark(pendingHighlight.current)) pendingHighlight.current = null;
  }, [spineHighlights, docVersion, firstShown, sanitizerVersion, book.theme, scrollToMark]);

  const checkSelection = useCallback(() => {
    const doc = docRef.current;
    const selection = doc?.getSelection();
    if (!doc || !selection || selection.rangeCount === 0 || selection.isCollapsed) {
      setSelected(null);
      return;
    }
    const range = selection.getRangeAt(0);
    const rect = range.getBoundingClientRect?.();
    const frameTop = frames.current.get(spineRef.current)?.getBoundingClientRect().top ?? 0;
    const above = frameTop + (rect?.top ?? 0) - 56;
    const top = above < 60 ? frameTop + (rect?.bottom ?? 0) + 12 : above;
    setSelected({ top: Math.max(60, top) });
  }, []);

  // The anchor walks the chapter text, so it is built once, on Highlight, from the live selection (S14).
  const anchorOfSelection = (): EpubTextAnchor | null => {
    const doc = docRef.current;
    const selection = doc?.getSelection();
    if (!doc || !selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
    return anchorFromRange(doc, selection.getRangeAt(0), spineRef.current, count, sanitizerVersion);
  };

  /** no anchor: say why when the passage is over the server's limit, otherwise just close the bar */
  const refuseSelection = () => {
    const length = docRef.current?.getSelection()?.toString().length ?? 0;
    setSelected((old) => (old && length > HIGHLIGHT_QUOTE_MAX_CHARS ? { ...old, tooLong: true } : null));
  };

  const addHighlight = (anchor: EpubTextAnchor, note: string | null) => {
    mutations.createHighlight.mutate(
      { unitId: ctx.unit.id, anchor, note },
      {
        onSuccess: () => {
          setNotice(t('annotations.announce.highlightAdded'));
          setNoteFor(null);
        },
        // with a note the sheet is still open and says it; without one, the list does
        onError: () => note === null && setAnnOpen(true),
      },
    );
    docRef.current?.getSelection()?.removeAllRanges();
    setSelected(null);
  };

  const step = useCallback(
    (direction: 'next' | 'prev') => goToSpine(spineRef.current + (direction === 'next' ? 1 : -1)),
    [goToSpine],
  );

  const handleKey = useCallback(
    (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      // the target may belong to the frame's document, where `instanceof Element` is false
      const node = event.target as Node | null;
      const target = node && 'closest' in node ? (node as Element) : null;
      if (target?.closest('input, select, textarea, button, a')) return;
      if (document.querySelector('dialog[open]')) return;
      // on a non-Latin layout (Arabic) `key` is not the printed letter: go by the physical key
      const isM = event.key === 'm' || (!/^[a-z]$/i.test(event.key) && event.code === 'KeyM');
      // with focus outside the frame the browser scrolls nothing: scroll the book from here
      const doc = docRef.current;
      if (doc && target?.ownerDocument !== doc) {
        const el = doc.scrollingElement ?? doc.documentElement;
        const screen = doc.documentElement.clientHeight;
        const page = screen * 0.9;
        const to = {
          ' ': el.scrollTop + (event.shiftKey ? -page : page),
          PageDown: el.scrollTop + page,
          PageUp: el.scrollTop - page,
          ArrowDown: el.scrollTop + KEY_SCROLL_PX,
          ArrowUp: el.scrollTop - KEY_SCROLL_PX,
          Home: 0,
          End: el.scrollHeight,
        }[event.key];
        if (to !== undefined) {
          event.preventDefault();
          el.scrollTop = Math.min(Math.max(0, to), Math.max(0, el.scrollHeight - screen));
          return;
        }
      }
      if (isM || event.key === 'Enter') {
        event.preventDefault();
        chrome.toggle();
      } else if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        const forward = (event.key === 'ArrowLeft') === rtl;
        step(forward ? 'next' : 'prev');
      }
    },
    [rtl, step, chrome.toggle],
  );
  useEffect(() => {
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [handleKey]);

  const current = manifest.spine[spine];

  /** The frame shows whatever the server sent, also a problem JSON: ask again to learn which error it is. */
  const explainFrame = async (url: string) => {
    docRef.current = null;
    let error: unknown;
    try {
      const response = await api.stream(url);
      void response.body?.cancel();
      if (frameRetried.current !== url) {
        frameRetried.current = url; // it was a passing failure: load the section once more by itself
        setFrameTry((n) => n + 1);
        return;
      }
      error = new Error('the section did not load');
    } catch (e) {
      error = e;
    }
    if (manifest.spine[spineRef.current]?.url === url) setFrameError({ url, error });
  };

  /** Everything a section needs before it is looked at; the copy buttons are part of its height. */
  const prepare = (doc: Document) => {
    setUp(doc);
    for (const el of Array.from(doc.querySelectorAll<HTMLElement>('[data-href]'))) {
      const copy = doc.createElement('button');
      copy.type = 'button';
      copy.className = 'os-copy';
      copy.textContent = t('reader.epub.copyLink');
      copy.addEventListener('click', () => {
        void navigator.clipboard?.writeText(el.getAttribute('data-href') ?? '');
        copy.textContent = t('reader.epub.copied');
        setTimeout(() => {
          copy.textContent = t('reader.epub.copyLink');
        }, 1500);
      });
      el.after(copy);
    }
  };

  const onFrameLoad = (index: number) => {
    const doc = frames.current.get(index)?.contentDocument;
    if (index !== spineRef.current) {
      if (!isChapter(doc)) {
        setAhead(null); // asked for again, and explained, only if the reader goes there
        return;
      }
      prepare(doc);
      ready.current.add(doc);
      if (quickToLayOut(doc)) setAhead({ index, laidOut: true });
      return;
    }
    if (!isChapter(doc)) {
      if (current) void explainFrame(current.url);
      return;
    }
    prepare(doc);
    showChapter(doc);
  };

  /** The section is loaded and in sight: place it, listen to it. */
  const showChapter = (doc: Document) => {
    frameRetried.current = null;
    docRef.current = doc;
    stopListening.current();
    const stops: (() => void)[] = [];
    stopListening.current = () => {
      for (const stop of stops.splice(0)) stop();
    };
    const listen = <K extends keyof DocumentEventMap>(
      type: K,
      heard: (event: DocumentEventMap[K]) => void,
    ) => {
      doc.addEventListener(type, heard, { passive: type === 'scroll' });
      stops.push(() => doc.removeEventListener(type, heard));
    };
    const later = (ms: number, run: () => void) => {
      const timer = setTimeout(run, ms);
      stops.push(() => clearTimeout(timer));
    };
    setFirstShown(true);
    setShown(spineRef.current);
    setSelected(null);
    setDocVersion((v) => v + 1);
    listen('selectionchange', checkSelection);
    listen('mouseup', checkSelection);
    listen('keyup', checkSelection);

    const scroller = () => doc.scrollingElement ?? doc.documentElement;
    const restore = () => {
      quiet.current = true;
      const el = scroller();
      const { fragment, progression } = target.current;
      if (fragment) doc.getElementById(fragment)?.scrollIntoView();
      else el.scrollTop = scrollTopFor(progression, el.scrollHeight, doc.documentElement.clientHeight);
      settleQuiet();
    };
    setFits(null);
    restore();
    let moved = false; // in this chapter, since it loaded
    // images and fonts change the height after load: re-apply once while the reader has not scrolled
    later(300, () => {
      if (!moved) restore();
    });
    later(400, () => {
      // laid out, and nothing to scroll
      const height = doc.documentElement.clientHeight;
      if (height > 0 && scroller().scrollHeight <= height) setFits(spineRef.current);
    });

    let frameId = 0;
    listen('scroll', () => {
      if (quiet.current || frameId) return;
      frameId = requestAnimationFrame(() => {
        frameId = 0;
        if (docRef.current !== doc) return; // left since: `spineRef` is another section's
        const el = scroller();
        moved = true;
        userMoved.current = true;
        checkSelection();
        writeProgress(
          spineRef.current,
          progressionOf(el.scrollTop, el.scrollHeight, doc.documentElement.clientHeight),
        );
      });
    });
    listen('keydown', handleKey);
    // the frame swallows the mouse: bring the bars up when it goes to the edge where they sit
    listen('mousemove', (event) => {
      const y = event.clientY;
      if (y < CHROME_EDGE || y > doc.documentElement.clientHeight - CHROME_EDGE) chrome.show();
    });
    listen('click', (event) => {
      const el = event.target as Element | null;
      const link = el?.closest('a');
      if (link) {
        event.preventDefault();
        const parsed = parseInternalHref(link.getAttribute('href') ?? '');
        if (parsed) goToSpine(parsed.spineIndex, parsed.fragment);
        return;
      }
      if (el?.closest('button')) return;
      const selection = doc.getSelection();
      if (selection && !selection.isCollapsed) return;
      chrome.toggle();
    });
  };

  // Another section: the one left is over (its frame is gone, nothing listens to it), and nothing waits behind the
  // new one yet. If the new one was waiting it is shown in the same frame; if not, its `load` shows it.
  // biome-ignore lint/correctness/useExhaustiveDependencies: only a change of section shows another document
  useLayoutEffect(() => {
    docRef.current = null;
    stopListening.current();
    setAhead(null);
    const doc = frames.current.get(spine)?.contentDocument;
    if (!doc || !ready.current.has(doc)) {
      setShown(null); // until it has loaded, nothing is fetched behind it
      return;
    }
    setUp(doc); // the style may have changed a moment ago
    showChapter(doc);
  }, [spine]);

  // Once the open section is shown (P-6: never before), the next one is loaded behind it, and laid out unless it is
  // very long.
  useEffect(() => {
    if (shown !== spine || spine + 1 >= count || savesData()) return;
    const timer = setTimeout(() => setAhead({ index: spine + 1, laidOut: false }), AHEAD_DELAY_MS);
    return () => clearTimeout(timer);
  }, [shown, spine, count]);

  // Late E35: jump to the saved section unless the reader has already moved.
  useEffect(() => {
    if (restored.current || sync.initial === undefined) return;
    restored.current = true;
    const locator = restoredLocator(sync.initial);
    if (!locator || userMoved.current) return;
    target.current = { progression: locator.progression, fragment: null };
    setSpine(clampIndex(locator.spine_index, count));
  }, [sync.initial, count]);

  // The last section that fits on one screen never scrolls, so it is finished once shown.
  useEffect(() => {
    if (fits === null || fits !== spine || spine < count - 1 || sync.initial === undefined) return;
    const saved = restoredLocator(sync.initial);
    // a late answer that is about to move the reader elsewhere wins
    if (!userMoved.current && saved && clampIndex(saved.spine_index, count) !== spine) return;
    writeProgress(spine, 1);
  }, [fits, spine, count, sync.initial, writeProgress]);

  const changeBook = (patch_: Partial<Book>) => {
    setLocal((l) => ({ ...l, ...patch_ }));
    patch({ reader_book: patch_ });
  };

  const prevIcon = rtl ? ChevronRight : ChevronLeft;
  const nextIcon = rtl ? ChevronLeft : ChevronRight;

  return (
    <div
      ref={wrapper}
      data-reading-theme={book.theme}
      className="reader-ink fixed inset-0 overflow-hidden bg-reading-bg text-reading-text"
    >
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
        {failed ? (
          <div className="flex size-full items-center justify-center p-5">
            <InlineError
              error={frameError.error}
              source={sourceName(ctx)}
              onRetry={() => {
                setFrameError(null);
                setFrameTry((n) => n + 1);
              }}
            />
          </div>
        ) : (
          // in the order of the book, so that a frame is never moved in the page: moving one loads it again
          manifest.spine.slice(spine, ahead?.index === spine + 1 ? spine + 2 : spine + 1).map((item, i) => (
            <ChapterFrame
              key={`${item.url}#${frameTry}`}
              url={item.url}
              title={t('reader.epub.frame')}
              shown={i === 0}
              laidOut={i === 0 || ahead?.laidOut === true}
              frameRef={(el) => {
                if (el) frames.current.set(spine + i, el);
                else frames.current.delete(spine + i);
              }}
              onDocument={setUp}
              onLoad={() => onFrameLoad(spine + i)}
            />
          ))
        )}
      </div>

      <TopBar visible={chrome.visible} onActivity={chrome.touch}>
        <BackToWork to={backTo} title={ctx.work.title} />
      </TopBar>

      <BottomBar visible={chrome.visible} onActivity={chrome.touch}>
        <PlaceRow
          dir={manifest.direction}
          prev={
            <ChromeStepButton
              label={t('reader.epub.prev')}
              icon={prevIcon}
              disabled={spine <= 0}
              onClick={() => step('prev')}
            />
          }
          words={
            <bdi>{t('reader.epub.position', { n: formatNumber(spine + 1), total: formatNumber(count) })}</bdi>
          }
          line={
            // how far into the book, filled from the side the book starts
            <div className="h-7 pt-1.5">
              <ReaderLine at={fractionOf(spine, progression, count)} />
            </div>
          }
          next={
            <ChromeStepButton
              label={t('reader.epub.next')}
              icon={nextIcon}
              iconAtEnd
              disabled={spine >= count - 1}
              onClick={() => step('next')}
            />
          }
        />
        <ToolRow dir={manifest.direction}>
          <ChromeIconButton
            label={t('reader.epub.toc')}
            caption={t('reader.epub.toc')}
            icon={List}
            onClick={() => setTocOpen(true)}
          />
          <BookmarkToggle captioned set={here !== undefined} busy={bookmarkBusy} onToggle={toggleBookmark} />
          <AnnotationsButton captioned onClick={() => setAnnOpen(true)} />
          <ChromeIconButton
            label={t('reader.settings.open')}
            caption={t('reader.tool.settings')}
            icon={Settings}
            onClick={() => setSettingsOpen(true)}
          />
        </ToolRow>
      </BottomBar>

      {selected ? (
        <SelectionBar
          top={selected.top}
          tooLong={selected.tooLong}
          onHighlight={() => {
            const anchor = anchorOfSelection();
            if (anchor) addHighlight(anchor, null);
            else refuseSelection();
          }}
          onHighlightWithNote={() => {
            const anchor = anchorOfSelection();
            if (anchor) {
              mutations.createHighlight.reset();
              setNoteFor(anchor);
            } else refuseSelection();
          }}
        />
      ) : null}
      <div role="status" aria-live="polite" className="sr-only">
        {notice}
      </div>
      <NoteSheet
        open={noteFor !== null}
        onClose={() => setNoteFor(null)}
        saving={mutations.createHighlight.isPending}
        error={mutations.createHighlight.error}
        onSave={(note) => {
          if (noteFor) addHighlight(noteFor, note);
        }}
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
        unplaced={unplaced}
        onJump={({ locator, highlightId }) => {
          if (locator.type === 'epub') goToLocator(locator, highlightId);
        }}
      />
      <Sheet open={tocOpen} onClose={() => setTocOpen(false)} title={t('reader.epub.toc')}>
        {manifest.toc.length === 0 ? (
          <p className="text-body text-text-muted">{t('reader.epub.tocEmpty')}</p>
        ) : (
          <ol className="-mx-5 flex max-h-[60dvh] flex-col overflow-y-auto">
            {manifest.toc.map((entry, i, toc) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: the table of contents is static and may repeat labels
              <li key={i}>
                <button
                  type="button"
                  aria-current={entry.spine_index === spine ? 'location' : undefined}
                  onClick={() => {
                    setTocOpen(false);
                    goToSpine(entry.spine_index, entry.fragment);
                  }}
                  style={{ paddingInlineStart: `calc(var(--space-5) + ${entry.depth} * var(--space-4))` }}
                  className="relative min-h-11 w-full pe-5 text-start text-body hover:bg-surface-sunk focus-visible:-outline-offset-2 aria-[current=location]:font-semibold"
                >
                  {/* one place, one ribbon: a file may hold several entries, and the first is its chapter */}
                  {entry.spine_index === spine && toc.findIndex((e) => e.spine_index === spine) === i ? (
                    <span aria-hidden="true" className="os-ribbon-side absolute inset-y-0 start-0 my-auto" />
                  ) : null}
                  <bdi>{entry.label}</bdi>
                </button>
              </li>
            ))}
          </ol>
        )}
      </Sheet>
      <BookSettingsSheet
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        book={book}
        rtl={arabic}
        onChange={changeBook}
      />
      <ConflictDialog
        server={firstShown ? sync.conflict : null}
        onGo={() => {
          const server = sync.goThere();
          if (server?.locator?.type === 'epub') {
            target.current = { progression: server.locator.progression, fragment: null };
            userMoved.current = false;
            const index = clampIndex(server.locator.spine_index, count);
            if (index === spineRef.current) {
              const doc = docRef.current;
              const el = doc?.scrollingElement;
              if (doc && el)
                el.scrollTop = scrollTopFor(
                  server.locator.progression,
                  el.scrollHeight,
                  doc.documentElement.clientHeight,
                );
            } else setSpine(index);
          }
        }}
        onStay={() => void sync.stayHere()}
      />
    </div>
  );
}
