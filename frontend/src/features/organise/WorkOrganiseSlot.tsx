import { Bookmark, ChevronDown, ChevronUp, NotebookPen, Pencil, Plus } from 'lucide-react';
import { Fragment, useId, useState } from 'react';
import { Link } from 'react-router';
import { Button } from '../../components/Button';
import { useT } from '../../i18n';
import { AddToCollectionSheet } from './AddToCollectionSheet';
import { CorrectionSheet } from './CorrectionSheet';
import { useNote, useWorkAnnotations, useWorkCollections, useWorkTags } from './hooks';
import { TagsEditor } from './TagsEditor';

const ROW =
  'flex min-h-11 items-center justify-between gap-3 rounded-control text-body no-underline hover:bg-fill';

/**
 * Work page "Organise" section (DESIGN §7): collections line, tags, note preview, bookmarks link and the
 * correction editor. No accent: the page's one accent stays on the read button.
 */
export function WorkOrganiseSlot({ workId }: { workId: string }) {
  const { t, tn, lang } = useT();
  const bodyId = useId();
  const [open, setOpen] = useState(false);
  const tags = useWorkTags(workId);
  const collections = useWorkCollections(workId);
  const note = useNote(workId);
  const annotations = useWorkAnnotations(workId);
  const [picking, setPicking] = useState(false);
  const [correcting, setCorrecting] = useState(false);

  const member = (collections.data?.items ?? []).filter((c) => c.has_work);
  const count = (annotations.data?.groups ?? []).reduce(
    (sum, g) => sum + g.bookmarks.length + g.highlights.length,
    0,
  );
  const text = note.data?.text ?? '';
  const names = new Intl.ListFormat(lang === 'ar' ? 'ar-u-nu-latn' : 'en', {
    type: 'unit',
    style: 'short',
  }).formatToParts(member.map((c) => c.name));
  const summary = [
    tn('organise.summary.collections', member.length),
    tn('organise.summary.tags', tags.data?.tags.length ?? 0),
    ...(text ? [t('organise.summary.note')] : []),
  ].join(' · ');
  const ChevronIcon = open ? ChevronUp : ChevronDown;

  return (
    <section
      aria-labelledby={`organise-${workId}`}
      className="flex flex-col border-t border-border pt-5 lg:border-t-0 lg:pt-0"
    >
      <h2 id={`organise-${workId}`} className="text-title-3 font-semibold">
        {t('organise.title')}
      </h2>

      <button
        type="button"
        className="flex min-h-11 w-full items-center justify-between gap-3 text-start text-small text-text-muted lg:hidden"
        aria-expanded={open}
        aria-controls={bodyId}
        onClick={() => setOpen((v) => !v)}
      >
        {summary}
        <ChevronIcon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
      </button>

      <div id={bodyId} className={`${open ? 'flex' : 'hidden lg:flex'} flex-col divide-y divide-border`}>
        <div className="flex flex-col items-start gap-1 py-3">
          <p className="text-small text-text-muted">
            {member.length ? (
              <>
                {t('organise.collections.in')}{' '}
                {names.map((part, i) =>
                  part.type === 'element' ? (
                    // biome-ignore lint/suspicious/noArrayIndexKey: parts are positional and never reorder
                    <bdi key={i}>{part.value}</bdi>
                  ) : (
                    // biome-ignore lint/suspicious/noArrayIndexKey: parts are positional and never reorder
                    <Fragment key={i}>{part.value}</Fragment>
                  ),
                )}
              </>
            ) : (
              t('organise.collections.none')
            )}
          </p>
          <Button variant="quiet" icon={Plus} className="-ms-4" onClick={() => setPicking(true)}>
            {t('organise.collections.add')}
          </Button>
        </div>

        <div className="py-3">
          <TagsEditor workId={workId} />
        </div>

        <div className="flex flex-col gap-1 py-3">
          {text ? (
            <p dir="auto" className="line-clamp-3 whitespace-pre-line font-read text-body text-text">
              {text}
            </p>
          ) : null}
          <Link to={`/works/${workId}/note`} className={ROW}>
            {text ? t('organise.note.edit') : t('organise.note.write')}
            <NotebookPen
              aria-hidden="true"
              size={20}
              strokeWidth={1.75}
              className="shrink-0 text-text-muted"
            />
          </Link>
          {annotations.isSuccess ? (
            <Link to={`/works/${workId}/annotations`} className={ROW}>
              {t('organise.annotations', { n: count })}
              <Bookmark
                aria-hidden="true"
                size={20}
                strokeWidth={1.75}
                className="shrink-0 text-text-muted"
              />
            </Link>
          ) : null}
        </div>

        <div className="py-2">
          <Button variant="quiet" icon={Pencil} className="-ms-4" onClick={() => setCorrecting(true)}>
            {t('organise.correct.open')}
          </Button>
        </div>
      </div>

      <AddToCollectionSheet workId={workId} open={picking} onClose={() => setPicking(false)} />
      <CorrectionSheet workId={workId} open={correcting} onClose={() => setCorrecting(false)} />
    </section>
  );
}
