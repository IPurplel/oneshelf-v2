import { useState } from 'react';
import type { SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { isKind, type Kind, type Report } from './SourceShelf';

/**
 * The sites of this search behind one button: jump to a site's row, and see which did not answer (they are last, and say
 * so). A column of names beside the results would compete with the books, so there is none.
 */
export function SiteJump({
  sources,
  reports,
  kind,
  progress,
}: {
  /** the sites that have, or may still have, a row below; in the order of the rows */
  sources: SourceInfo[];
  reports: Readonly<Record<string, Report>>;
  kind: Kind;
  /** answered of asked: beside the button's word where the sentence has no room (a phone) */
  progress: { answered: number; asked: number };
}) {
  const { t, formatNumber } = useT();
  const [open, setOpen] = useState(false);

  const jump = (id: string) => {
    setOpen(false);
    // after the sheet has closed and handed the focus back: go to the row and leave the focus there
    setTimeout(() => {
      const section = document.getElementById(`src-${id}`)?.closest('section');
      section?.focus({ preventScroll: true });
      section?.scrollIntoView?.({ block: 'start' }); // (no such method in the test DOM)
    });
  };

  return (
    <>
      <Button
        aria-haspopup="dialog"
        className="ms-auto shrink-0 max-lg:px-3 lg:ms-0"
        onClick={() => setOpen(true)}
      >
        {t('search.index.button')}
        <bdi dir="ltr" aria-hidden="true" className="font-normal text-text-muted tabular-nums lg:hidden">
          {formatNumber(progress.answered)}/{formatNumber(progress.asked)}
        </bdi>
      </Button>
      <Sheet open={open} onClose={() => setOpen(false)} title={t('search.index.button')}>
        <nav aria-label={t('search.index.label')}>
          <ul className="m-0 flex list-none flex-col p-0">
            {sources.map((source) => {
              const report = reports[source.id];
              const state = report?.state ?? 'loading';
              return (
                <li key={source.id} className="border-b border-border">
                  <a
                    href={`#src-${source.id}`}
                    onClick={(event) => {
                      event.preventDefault();
                      jump(source.id);
                    }}
                    className="os-press flex min-h-12 items-center justify-between gap-3 rounded-control px-2 text-body text-text no-underline hover:bg-fill"
                  >
                    {/* wraps: cutting a name in two scripts on one line takes the start of its second part */}
                    <span dir="auto" className="os-title line-clamp-2 min-w-0 py-1">
                      {source.name}
                    </span>
                    <span className="shrink-0 text-small text-text-muted tabular-nums">
                      {state === 'loading'
                        ? '…'
                        : state === 'failed'
                          ? t('search.index.failed')
                          : formatNumber(
                              report?.items.filter((i) => isKind(i.content_type, kind)).length ?? 0,
                            )}
                    </span>
                  </a>
                </li>
              );
            })}
          </ul>
        </nav>
      </Sheet>
    </>
  );
}
