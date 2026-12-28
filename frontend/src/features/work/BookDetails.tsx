import { useQuery } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import { type ReactNode, useId } from 'react';
import type { Track, Unit, WorkDetail } from '../../api/types';
import { useT } from '../../i18n';
import { readerContextQuery } from '../reader/readerApi';

/**
 * A book has no chapter list; this says what it is, from what the app already holds: its type, format (read off the
 * reader context the page has already warmed; never a request of its own), language, its page at the source and the
 * copy on the server.
 */
export function BookDetails({
  work,
  track,
  unit,
  targetId,
  languages,
  sourceName,
  copy,
  picker,
}: {
  work: WorkDetail;
  track: Track | undefined;
  unit: Unit | undefined;
  targetId: string | undefined;
  languages: string;
  sourceName: string;
  /** download state and its menu; null when there is nothing to say or do */
  copy: ReactNode;
  /** the language choice, when the book has more than one */
  picker: ReactNode;
}) {
  const { t } = useT();
  const id = useId();
  const context = useQuery({ ...readerContextQuery(targetId ?? ''), enabled: false }).data;
  const format = context?.kind === 'epub' ? 'EPUB' : context?.page_source === 'pdf' ? 'PDF' : null;
  const link = unit && unit.availability !== 'external' ? track?.source_url : null;
  const rows: [string, ReactNode][] = [
    [t('work.details.type'), t(`organise.correct.type.${work.content_type}` as 'organise.correct.type.book')],
  ];
  if (format) rows.push([t('work.details.format'), <bdi key="f">{format}</bdi>]);
  if (!picker && languages) rows.push([t('work.details.language'), languages]);
  if (link)
    rows.push([
      t('work.details.source'),
      <a
        key="s"
        href={link}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex min-h-11 items-center gap-2"
      >
        {t('work.openOn', { source: sourceName })}
        <ExternalLink aria-hidden="true" size={16} strokeWidth={1.75} />
      </a>,
    ]);
  if (copy) rows.push([t('work.details.copy'), copy]);
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="text-title-3 font-semibold lg:text-title-2">
        {t('work.details.title')}
      </h2>
      {picker}
      <dl className="m-0 flex max-w-prose flex-col">
        {rows.map(([term, value]) => (
          <div key={term} className="flex min-h-12 items-center gap-4 border-b border-border">
            <dt className="w-28 shrink-0 text-small text-text-muted">{term}</dt>
            <dd className="m-0 flex min-w-0 flex-1 flex-wrap items-center gap-2 text-body">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
