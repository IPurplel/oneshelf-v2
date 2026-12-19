import { ChevronLeft, ChevronRight, List, Settings } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { keys } from '../../api/keys';
import type { BookManifest, Locator, ProfileSettings, Progress, ReaderContext } from '../../api/types';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { ChromeIconButton, ChromeIconLink } from './ChromeControls';
import { ConflictDialog } from './ConflictDialog';
import { buildReadingCss } from './epubCss';
import { clampIndex, fractionOf, parseInternalHref, progressionOf, scrollTopFor } from './epubMath';
import { BottomBar, TopBar } from './ReaderChrome';
import { InlineError, PreparingView, ReaderFrame, ReaderLoading } from './ReaderFrame';
import { fetchBook, isPreparing } from './readerApi';
import { BookSettingsSheet } from './SettingsSheet';
import { useBookResource } from './useBookResource';
import { useChrome } from './useChrome';
import { useProgressSync } from './useProgressSync';
import { useReaderSettings } from './useReaderSettings';

type Book = ProfileSettings['reader_book'];
const DEFAULT_BOOK: Book = { theme: 'light', font: 'serif', font_scale: 1, line_height: 1.6 };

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

function restoredLocator(progress: Progress | null | undefined) {
  const locator = progress?.locator;
  if (locator?.type !== 'epub' || progress?.state === 'read') return null;
  return locator;
}

export function EpubReader({ ctx }: { ctx: ReaderContext }) {
  const unitId = ctx.unit.id;
  const backTo = `/works/${ctx.work.id}`;
  const settings = useReaderSettings();
  const sync = useProgressSync(unitId, ctx.work.id);
  const book = useBookResource(keys.book(unitId), () => fetchBook(unitId));
  if (book.isError)
    return (
      <ReaderFrame backTo={backTo}>
        <InlineError error={book.error} onRetry={() => void book.refetch()} />
      </ReaderFrame>
    );
  if (book.isPending || !settings.settled) return <ReaderLoading />;
  if (isPreparing(book.data)) return <PreparingView preparing={book.data} backTo={backTo} />;
  return (
    <EpubViewer
      ctx={ctx}
      manifest={book.data}
      stored={settings.settings?.reader_book}
      patch={settings.patch}
      sync={sync}
    />
  );
}

interface ViewerProps {
  ctx: ReaderContext;
  manifest: BookManifest;
  stored: Book | undefined;
  patch: ReturnType<typeof useReaderSettings>['patch'];
  sync: ReturnType<typeof useProgressSync>;
}

function EpubViewer({ ctx, manifest, stored, patch, sync }: ViewerProps) {
  const { t, formatNumber } = useT();
  const count = manifest.spine.length;
  const backTo = `/works/${ctx.work.id}`;
  const rtl = manifest.direction === 'rtl';
  const arabic = rtl || /^ar/i.test(manifest.language ?? '');

  const [local, setLocal] = useState<Partial<Book>>({});
  const book: Book = { ...DEFAULT_BOOK, ...stored, ...local };
  const [spine, setSpine] = useState(() =>
    clampIndex(restoredLocator(sync.initial)?.spine_index ?? 0, count),
  );
  const [tocOpen, setTocOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [firstShown, setFirstShown] = useState(false);
  const chrome = useChrome(tocOpen || settingsOpen);

  const frame = useRef<HTMLIFrameElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const docRef = useRef<Document | null>(null);
  const restored = useRef(sync.initial !== undefined);
  const userMoved = useRef(false);
  const quiet = useRef(true);
  const spineRef = useRef(spine);
  spineRef.current = spine;
  const target = useRef<{ progression: number; fragment: string | null }>({
    progression: restoredLocator(sync.initial)?.progression ?? 0,
    fragment: null,
  });
  const { save } = sync;

  const writeProgress = useCallback(
    (spineIndex: number, progression: number) => {
      const last = spineIndex >= count - 1 && progression >= 0.98;
      const locator: Locator = { type: 'epub', spine_index: spineIndex, progression, spine_count: count };
      save(locator, last ? 1 : fractionOf(spineIndex, progression, count), last ? 'read' : 'partial');
    },
    [count, save],
  );

  const applyStyle = useCallback(() => {
    const doc = docRef.current;
    const host = wrapper.current;
    if (!doc || !host) return;
    const own = getComputedStyle(host);
    const root = getComputedStyle(document.documentElement);
    const css = buildReadingCss({
      scale: book.font_scale,
      lineHeight: book.line_height,
      font: book.font,
      rtl: arabic,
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
    let style = doc.getElementById('os-reading');
    if (!style) {
      style = doc.createElement('style');
      style.id = 'os-reading';
      (doc.head ?? doc.documentElement).appendChild(style);
    }
    style.textContent = css;
  }, [book.font_scale, book.line_height, book.font, arabic]);

  // Re-style the open document when a setting or the theme changes.
  // biome-ignore lint/correctness/useExhaustiveDependencies: the theme is read from the wrapper's computed style
  useEffect(() => applyStyle(), [applyStyle, book.theme]);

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

  const step = useCallback(
    (direction: 'next' | 'prev') => goToSpine(spineRef.current + (direction === 'next' ? 1 : -1)),
    [goToSpine],
  );

  const handleKey = useCallback(
    (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest('input, select, textarea, button, a')) return;
      if (document.querySelector('dialog[open]')) return;
      if (event.key === 'm' || event.key === 'Enter') {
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

  const onFrameLoad = () => {
    const doc = frame.current?.contentDocument;
    if (!doc) return;
    docRef.current = doc;
    doc.documentElement.dir = manifest.direction;
    if (manifest.language) doc.documentElement.lang = manifest.language;
    applyStyle();
    setFirstShown(true);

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

    const scroller = () => doc.scrollingElement ?? doc.documentElement;
    const restore = () => {
      quiet.current = true;
      const el = scroller();
      const { fragment, progression } = target.current;
      if (fragment) doc.getElementById(fragment)?.scrollIntoView();
      else el.scrollTop = scrollTopFor(progression, el.scrollHeight, doc.documentElement.clientHeight);
      setTimeout(() => {
        quiet.current = false;
      }, 120);
    };
    restore();
    // images and fonts change the height after load: re-apply once while the reader has not scrolled
    const late = setTimeout(() => {
      if (quiet.current === false && !userMoved.current) return;
      restore();
    }, 300);

    let frameId = 0;
    doc.addEventListener(
      'scroll',
      () => {
        if (quiet.current || frameId) return;
        frameId = requestAnimationFrame(() => {
          frameId = 0;
          const el = scroller();
          userMoved.current = true;
          writeProgress(
            spineRef.current,
            progressionOf(el.scrollTop, el.scrollHeight, doc.documentElement.clientHeight),
          );
        });
      },
      { passive: true },
    );
    doc.addEventListener('keydown', handleKey);
    doc.addEventListener('click', (event) => {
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
    return () => clearTimeout(late);
  };

  // Late E35: jump to the saved section unless the reader has already moved.
  useEffect(() => {
    if (restored.current || sync.initial === undefined) return;
    restored.current = true;
    const locator = restoredLocator(sync.initial);
    if (!locator || userMoved.current) return;
    target.current = { progression: locator.progression, fragment: null };
    setSpine(clampIndex(locator.spine_index, count));
  }, [sync.initial, count]);

  const changeBook = (patch_: Partial<Book>) => {
    setLocal((l) => ({ ...l, ...patch_ }));
    patch({ reader_book: patch_ });
  };

  const current = manifest.spine[spine];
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
        {current ? (
          <iframe
            key={current.url}
            ref={frame}
            title={t('reader.epub.frame')}
            sandbox="allow-same-origin"
            src={current.url}
            onLoad={onFrameLoad}
            className="block size-full border-0 bg-reading-bg"
          />
        ) : null}
      </div>

      <TopBar visible={chrome.visible} onActivity={chrome.touch}>
        <ChromeIconLink to={backTo} label={t('reader.back')} icon={ChevronLeft} mirrorInRtl />
        <p className="min-w-0 flex-1 truncate text-body">
          <bdi className="font-read">{ctx.work.title}</bdi>
        </p>
        <ChromeIconButton
          label={t('reader.settings.open')}
          icon={Settings}
          onClick={() => setSettingsOpen(true)}
        />
      </TopBar>

      <BottomBar visible={chrome.visible} onActivity={chrome.touch}>
        <div dir={manifest.direction} className="mx-auto flex w-full max-w-180 items-center gap-1">
          <ChromeIconButton
            label={t('reader.epub.prev')}
            icon={prevIcon}
            disabled={spine <= 0}
            onClick={() => step('prev')}
          />
          <p className={cx('min-w-0 flex-1 truncate text-center text-small tabular-nums')}>
            {t('reader.epub.position', { n: formatNumber(spine + 1), total: formatNumber(count) })}
          </p>
          <ChromeIconButton label={t('reader.epub.toc')} icon={List} onClick={() => setTocOpen(true)} />
          <ChromeIconButton
            label={t('reader.epub.next')}
            icon={nextIcon}
            disabled={spine >= count - 1}
            onClick={() => step('next')}
          />
        </div>
      </BottomBar>

      <Sheet open={tocOpen} onClose={() => setTocOpen(false)} title={t('reader.epub.toc')}>
        {manifest.toc.length === 0 ? (
          <p className="text-body text-text-muted">{t('reader.epub.tocEmpty')}</p>
        ) : (
          <ol className="-mx-5 flex max-h-[60dvh] flex-col overflow-y-auto">
            {manifest.toc.map((entry, i) => (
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
                  className="min-h-11 w-full pe-5 text-start text-body hover:bg-surface-sunk aria-[current=location]:font-semibold"
                >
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
