import { CircleAlert, Pencil, Trash2 } from 'lucide-react';
import { type ReactNode, useState } from 'react';
import { Link } from 'react-router';
import type { Bookmark, Highlight, Locator } from '../../api/types';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { Field } from '../../components/Field';
import { IconButton } from '../../components/IconButton';
import { type I18n, useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { atParam } from './anchors';
import type { AnnotationMutations } from './annotationsApi';
import { BOOKMARK_LABEL_MAX_CHARS, HIGHLIGHT_NOTE_MAX_CHARS } from './constants';

export function locatorLabel(locator: Locator, i18n: I18n): string {
  const { t, formatNumber, formatPercent } = i18n;
  if (locator.type === 'pages')
    return t('annotations.bookmark.page', {
      n: formatNumber(locator.page_index + 1),
      total: formatNumber(locator.page_count),
    });
  return t('annotations.bookmark.section', {
    n: formatNumber(locator.spine_index + 1),
    percent: formatPercent(locator.progression),
  });
}

export function highlightLabel(h: Highlight, i18n: I18n): string {
  const { t, formatNumber } = i18n;
  return h.anchor.type === 'page_region'
    ? t('annotations.highlight.page', { n: formatNumber(h.anchor.page_index + 1) })
    : t('annotations.highlight.section', { n: formatNumber(h.anchor.spine_index + 1) });
}

export const openLocatorOfHighlight = (h: Highlight): Locator =>
  h.anchor.type === 'page_region'
    ? { type: 'pages', page_index: h.anchor.page_index, page_count: h.anchor.page_count }
    : { type: 'epub', spine_index: h.anchor.spine_index, progression: 0, spine_count: h.anchor.spine_count };

export const readerLink = (unitId: string, locator: Locator): string =>
  `/read/${unitId}?at=${atParam(locator)}`;

interface ListProps {
  bookmarks: Bookmark[];
  highlights: Highlight[];
  mutations: AnnotationMutations;
  /** highlight ids the open chapter could not place in its text */
  unplaced?: ReadonlySet<string>;
  /** in the reader: jump within the open unit */
  onJump?: (target: { locator: Locator; highlightId?: string }) => void;
  /** on the work screen: a link into the reader */
  linkFor?: (unitId: string, locator: Locator) => string;
}

/** Rows of one unit's bookmarks and highlights, with edit and delete. Used by the reader sheet and the work screen. */
export function AnnotationList({ bookmarks, highlights, mutations, unplaced, onJump, linkFor }: ListProps) {
  const i18n = useT();
  const { t } = i18n;
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  // a row with a note or label is confirmed before it goes (S13); a bare one deletes at once
  const [confirm, setConfirm] = useState<
    { kind: 'bookmark'; row: Bookmark } | { kind: 'highlight'; row: Highlight } | null
  >(null);
  const askDelete = (target: NonNullable<typeof confirm>, text: string | null) => {
    if (text) setConfirm(target);
    else if (target.kind === 'bookmark') mutations.deleteBookmark.mutate(target.row);
    else mutations.deleteHighlight.mutate(target.row);
  };
  const confirmed = () => {
    if (confirm?.kind === 'bookmark') mutations.deleteBookmark.mutate(confirm.row);
    else if (confirm) mutations.deleteHighlight.mutate(confirm.row);
    setConfirm(null);
  };

  const open = (unitId: string, locator: Locator, label: string, highlightId?: string): ReactNode =>
    linkFor ? (
      <Link
        to={linkFor(unitId, locator)}
        className="inline-flex min-h-11 items-center pe-3 text-body underline underline-offset-3"
      >
        {t('annotations.open')}
        <span className="sr-only"> · {label}</span>
      </Link>
    ) : (
      <Button
        variant="quiet"
        className="-ms-4"
        aria-label={`${t('annotations.jump')} · ${label}`}
        onClick={() => onJump?.({ locator, highlightId })}
      >
        {t('annotations.open')}
      </Button>
    );

  const editor = (
    save: (text: string | null, done: () => void) => void,
    busy: boolean,
    kind: 'bookmark' | 'highlight',
  ) => (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        // what was typed stays on screen until it is stored; another row may be open by then
        const id = editing;
        save(draft.trim() === '' ? null : draft.trim(), () => setEditing((now) => (now === id ? null : now)));
      }}
    >
      <Field
        label={kind === 'bookmark' ? t('annotations.label.label') : t('annotations.note.label')}
        value={draft}
        onChange={setDraft}
        multiline={kind === 'highlight'}
        rows={3}
        maxLength={kind === 'bookmark' ? BOOKMARK_LABEL_MAX_CHARS : HIGHLIGHT_NOTE_MAX_CHARS}
        autoFocus
      />
      <div className="flex gap-2">
        <Button type="submit" variant="secondary" loading={busy}>
          {t('annotations.save')}
        </Button>
        <Button variant="quiet" onClick={() => setEditing(null)}>
          {t('annotations.cancel')}
        </Button>
      </div>
    </form>
  );

  const startEdit = (id: string, current: string | null) => {
    setDraft(current ?? '');
    setEditing(id);
  };

  /** where it is: the facts apart, never joined */
  const where = (facts: string[], alone: boolean) => (
    <p
      className={cx(
        'flex flex-wrap gap-x-3 tabular-nums',
        alone ? 'text-body' : 'text-small text-text-muted',
      )}
    >
      {facts.map((fact) => (
        <bdi key={fact}>{fact}</bdi>
      ))}
    </p>
  );
  const factsOf = (locator: Locator): string[] =>
    locator.type === 'epub'
      ? [
          t('annotations.highlight.section', { n: i18n.formatNumber(locator.spine_index + 1) }),
          t('annotations.bookmark.at', { percent: i18n.formatPercent(locator.progression) }),
        ]
      : [locatorLabel(locator, i18n)];

  const tools = (editLabel: string, onEdit: () => void, deleteLabel: string, onDelete: () => void) => (
    <>
      <IconButton label={editLabel} icon={Pencil} onClick={onEdit} />
      <IconButton label={deleteLabel} icon={Trash2} onClick={onDelete} />
    </>
  );

  return (
    <div className="flex flex-col gap-5">
      {bookmarks.length > 0 ? (
        <div className="flex flex-col">
          <h3 className="text-small font-semibold text-text-muted">{t('annotations.bookmarks')}</h3>
          <ul className="flex flex-col divide-y divide-border">
            {bookmarks.map((b) => {
              const label = locatorLabel(b.locator, i18n);
              return (
                <li key={b.id} className="flex flex-col gap-1 py-3">
                  {editing === b.id ? (
                    editor(
                      (label, done) => mutations.patchBookmark.mutate({ row: b, label }, { onSuccess: done }),
                      mutations.patchBookmark.isPending,
                      'bookmark',
                    )
                  ) : (
                    <>
                      {where(factsOf(b.locator), !b.label)}
                      {b.label ? (
                        <p dir="auto" className="text-start font-read text-lead">
                          {b.label}
                        </p>
                      ) : null}
                      <div className="flex flex-wrap items-center gap-1">
                        {open(b.unit_id, b.locator, label)}
                        {tools(
                          t('annotations.edit.bookmark'),
                          () => startEdit(b.id, b.label),
                          t('annotations.delete.bookmark'),
                          () => askDelete({ kind: 'bookmark', row: b }, b.label),
                        )}
                      </div>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
      {highlights.length > 0 ? (
        <div className="flex flex-col">
          <h3 className="text-small font-semibold text-text-muted">{t('annotations.highlights')}</h3>
          <ul className="flex flex-col divide-y divide-border">
            {highlights.map((h) => {
              const label = highlightLabel(h, i18n);
              return (
                <li key={h.id} className="flex flex-col gap-1 py-3">
                  {editing === h.id ? (
                    editor(
                      (note, done) => mutations.patchHighlight.mutate({ row: h, note }, { onSuccess: done }),
                      mutations.patchHighlight.isPending,
                      'highlight',
                    )
                  ) : (
                    <>
                      {/* where it is, the words marked, the note */}
                      {where([label], h.anchor.type !== 'epub_text' && !h.note)}
                      {h.anchor.type === 'epub_text' ? (
                        <p dir="auto" className="line-clamp-3 text-start font-read text-lead">
                          {h.anchor.exact}
                        </p>
                      ) : null}
                      {h.note ? (
                        <p
                          dir="auto"
                          className="whitespace-pre-line text-start font-read text-body text-text-muted"
                        >
                          {h.note}
                        </p>
                      ) : null}
                      {unplaced?.has(h.id) ? (
                        <p className="flex items-start gap-2 text-small text-text-muted">
                          <CircleAlert
                            aria-hidden="true"
                            size={20}
                            strokeWidth={1.75}
                            className="shrink-0 text-warning"
                          />
                          {t('annotations.highlight.unplaced')}
                        </p>
                      ) : null}
                      <div className="flex flex-wrap items-center gap-1">
                        {open(h.unit_id, openLocatorOfHighlight(h), label, h.id)}
                        {tools(
                          t('annotations.edit.highlight'),
                          () => startEdit(h.id, h.note),
                          t('annotations.delete.highlight'),
                          () => askDelete({ kind: 'highlight', row: h }, h.note),
                        )}
                      </div>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
      <Dialog
        open={confirm !== null}
        onClose={() => setConfirm(null)}
        title={
          confirm?.kind === 'bookmark'
            ? t('annotations.delete.confirm.bookmark.title')
            : t('annotations.delete.confirm.highlight.title')
        }
        description={t('annotations.delete.confirm.body')}
      >
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => setConfirm(null)}>
            {t('annotations.delete.confirm.no')}
          </Button>
          <Button variant="quiet" onClick={confirmed}>
            {t('annotations.delete.confirm.yes')}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
