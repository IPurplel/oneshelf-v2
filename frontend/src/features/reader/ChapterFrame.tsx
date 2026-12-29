import { type Ref, useEffect, useRef } from 'react';
import { useLatest } from './useProgressSync';

interface Props {
  url: string;
  title: string;
  /** the section on screen; the other one is the next section, waiting out of sight */
  shown: boolean;
  /** the waiting section may be laid out */
  laidOut: boolean;
  frameRef: Ref<HTMLIFrameElement>;
  /** the section's document exists, its text is still arriving: styled now, it is laid out once and not twice */
  onDocument: (doc: Document) => void;
  onLoad: () => void;
}

/**
 * One section of the book in its sandboxed frame (INV-12: same origin to measure it, never scripts). The waiting
 * one is `display: none` until it may be laid out, then `invisible`: laid out at its real size. Either way nobody
 * can see, focus or search it.
 */
export function ChapterFrame({ url, title, shown, laidOut, frameRef, onDocument, onLoad }: Props) {
  const own = useRef<HTMLIFrameElement | null>(null);
  const latest = useLatest(onDocument);
  const looking = useRef(0);
  // No event says that a frame got its document, so look once per drawn frame until it does. `load` still styles
  // the section when this never sees it (a hidden tab draws no frames).
  useEffect(() => {
    looking.current = requestAnimationFrame(function look() {
      const doc = own.current?.contentDocument;
      if (doc?.head && doc.URL !== 'about:blank') latest.current(doc);
      else looking.current = requestAnimationFrame(look);
    });
    return () => cancelAnimationFrame(looking.current);
  }, [latest]);
  return (
    <iframe
      ref={(el) => {
        own.current = el;
        if (typeof frameRef === 'function') frameRef(el);
      }}
      title={shown ? title : undefined}
      aria-hidden={shown ? undefined : true}
      tabIndex={shown ? undefined : -1}
      sandbox="allow-same-origin"
      src={url}
      onLoad={() => {
        cancelAnimationFrame(looking.current);
        onLoad();
      }}
      className={`absolute inset-0 block size-full border-0 bg-reading-bg ${shown ? '' : laidOut ? 'invisible' : 'hidden'}`}
    />
  );
}
