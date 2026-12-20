import { ChevronDown, ChevronUp } from 'lucide-react';
import { Fragment, useId, useState } from 'react';
import { Link } from 'react-router';
import { Button } from '../../components/Button';
import { useT } from '../../i18n';
import { AddToCollectionSheet } from './AddToCollectionSheet';
import { CorrectionSheet } from './CorrectionSheet';
import { useNote, useWorkAnnotations, useWorkCollections, useWorkTags } from './hooks';
import { TagsEditor } from './TagsEditor';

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
      className="mt-6 flex flex-col gap-3 border-t border-border pt-5"
    >
      <h2 id={`organise-${workId}`} className="text-title-3 font-semibold">
        {t('organise.title')}
      </h2>

      <Button
        className="w-full justify-between lg:hidden"
        aria-expanded={open}
        aria-controls={bodyId}
        icon={ChevronIcon}
        onClick={() => setOpen((v) => !v)}
      >
        {summary}
      </Button>

      <div id={bodyId} className={`${open ? 'flex' : 'hidden lg:flex'} flex-col gap-5`}>
        <div className="flex flex-col items-start gap-2">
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
          <Button onClick={() => setPicking(true)}>{t('organise.collections.add')}</Button>
        </div>

        <TagsEditor workId={workId} />

        <div className="flex flex-col items-start gap-2">
          <h3 className="text-small font-medium">{t('organise.note.title')}</h3>
          {text ? (
            <p dir="auto" className="line-clamp-3 whitespace-pre-line font-read text-body text-text">
              {text}
            </p>
          ) : null}
          <Link
            to={`/works/${workId}/note`}
            className="inline-flex min-h-11 items-center underline underline-offset-3"
          >
            {text ? t('organise.note.edit') : t('organise.note.write')}
          </Link>
        </div>

        {annotations.isSuccess ? (
          <Link
            to={`/works/${workId}/annotations`}
            className="inline-flex min-h-11 items-center underline underline-offset-3"
          >
            {t('organise.annotations', { n: count })}
          </Link>
        ) : null}

        <Button variant="quiet" className="self-start" onClick={() => setCorrecting(true)}>
          {t('organise.correct.open')}
        </Button>
      </div>

      <AddToCollectionSheet workId={workId} open={picking} onClose={() => setPicking(false)} />
      <CorrectionSheet workId={workId} open={correcting} onClose={() => setCorrecting(false)} />
    </section>
  );
}
