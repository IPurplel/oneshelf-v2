import { useLayoutEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';

/** The first letter with a direction decides which way a piece of prose reads. */
const RTL_FIRST = /^[^\p{L}]*[\p{Script=Arabic}\p{Script=Hebrew}]/u;

/**
 * A work's description: prose, so it reads in its own direction whatever the page's, and its "More" stands where its
 * lines start. A few lines until asked for; "More" is there only when something is cut.
 */
export function Description({ text }: { text: string }) {
  const { t } = useT();
  const ref = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  // a guess until the lines are measured
  const [cut, setCut] = useState(text.length > 140);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || expanded || !text) return;
    const measure = () => {
      if (el.clientHeight > 0) setCut(el.scrollHeight > el.clientHeight + 1);
    };
    const observer = new ResizeObserver(measure); // also reports once when it starts
    observer.observe(el);
    return () => observer.disconnect();
  }, [expanded, text]);

  return (
    <div dir={RTL_FIRST.test(text) ? 'rtl' : 'ltr'} className="flex max-w-prose flex-col items-start">
      <p
        ref={ref}
        dir="auto"
        className={cx(
          'w-full text-start text-body wrap-anywhere',
          expanded ? 'whitespace-pre-line' : 'line-clamp-2 md:line-clamp-3 xl:line-clamp-7',
        )}
      >
        {text}
      </p>
      {cut || expanded ? (
        <button
          type="button"
          aria-expanded={expanded}
          onClick={() => setExpanded((v) => !v)}
          className="os-press min-h-11 min-w-11 rounded-control text-start text-small font-medium underline underline-offset-3"
        >
          {t(expanded ? 'work.description.less' : 'work.description.more')}
        </button>
      ) : null}
    </div>
  );
}
