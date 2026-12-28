import { ChevronDown, ChevronUp } from 'lucide-react';
import { Fragment, useId, useState } from 'react';
import { Link } from 'react-router';
import { useT } from '../../i18n';
import { AddToCollectionSheet } from './AddToCollectionSheet';
import { CorrectionSheet } from './CorrectionSheet';
import { useNote, useWorkAnnotations, useWorkCollections, useWorkTags } from './hooks';
import { TagsEditor } from './TagsEditor';

/** Every action here is a line of underlined words: quiet beside the chapters, 44 px tall, level with the text. */
const QUIET =
  'os-press inline-flex min-h-11 max-w-full items-center self-start rounded-control text-start text-small font-medium underline underline-offset-3 hover:bg-fill';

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
  const summary = new Intl.ListFormat(lang === 'ar' ? 'ar-u-nu-latn' : 'en', {
    type: 'unit',
    style: 'short',
  }).format([
    tn('organise.summary.collections', member.length),
    tn('organise.summary.tags', tags.data?.tags.length ?? 0),
    ...(text ? [t('organise.summary.note')] : []),
  ]);
  const ChevronIcon = open ? ChevronUp : ChevronDown;

  return (
    <section
      aria-labelledby={`organise-${workId}`}
      className="flex flex-col border-t border-border pt-3 lg:border-t-0 lg:pt-0"
    >
      {/* a phone: one line that opens. A desktop: a narrow column that stays open. */}
      <div className="flex min-h-11 items-center gap-3">
        <h2 id={`organise-${workId}`} className="shrink-0 font-ui text-body font-semibold">
          {t('organise.title')}
        </h2>
        <button
          type="button"
          className="flex min-h-11 min-w-0 flex-1 items-center justify-end gap-2 rounded-control text-end text-small text-text-muted lg:hidden"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen((v) => !v)}
        >
          {summary}
          <ChevronIcon aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
        </button>
      </div>

      <div id={bodyId} className={`${open ? 'flex' : 'hidden lg:flex'} flex-col gap-5 pb-4`}>
        <div className="flex flex-col">
          <p className="text-small text-text-muted wrap-anywhere">
            {member.length ? (
              <>
                {t('organise.collections.in')}{' '}
                {names.map((part, i) =>
                  part.type === 'element' ? (
                    // biome-ignore lint/suspicious/noArrayIndexKey: parts are positional and never reorder
                    <bdi key={i} className="text-text">
                      {part.value}
                    </bdi>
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
          <button type="button" className={QUIET} onClick={() => setPicking(true)}>
            {t('organise.collections.add')}
          </button>
        </div>

        <TagsEditor workId={workId} />

        <div className="flex flex-col">
          {text ? (
            <p
              dir="auto"
              className="line-clamp-3 whitespace-pre-line text-start font-read text-body text-text wrap-anywhere"
            >
              {text}
            </p>
          ) : null}
          <Link to={`/works/${workId}/note`} className={QUIET}>
            {text ? t('organise.note.edit') : t('organise.note.write')}
          </Link>
          {annotations.isSuccess ? (
            <Link to={`/works/${workId}/annotations`} className={QUIET}>
              {t('organise.annotations', { n: count })}
            </Link>
          ) : null}
          <button type="button" className={QUIET} onClick={() => setCorrecting(true)}>
            {t('organise.correct.open')}
          </button>
        </div>
      </div>

      <AddToCollectionSheet workId={workId} open={picking} onClose={() => setPicking(false)} />
      <CorrectionSheet workId={workId} open={correcting} onClose={() => setCorrecting(false)} />
    </section>
  );
}
