import { useState } from 'react';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { ChromeButton } from '../reader/ChromeControls';
import { HIGHLIGHT_NOTE_MAX_CHARS } from './constants';

/**
 * The small action bar above an EPUB text selection, in the chrome colours (DESIGN §7). Positioned in the
 * parent document from the selection's rectangle; centred horizontally so it never needs a physical side.
 */
export function SelectionBar({
  top,
  onHighlight,
  onHighlightWithNote,
}: {
  top: number;
  onHighlight: () => void;
  onHighlightWithNote: () => void;
}) {
  const { t } = useT();
  return (
    <div
      style={{ top }}
      className="pointer-events-none fixed inset-x-0 z-(--layer-reader-chrome) flex justify-center"
    >
      <div
        role="toolbar"
        // keep the selection alive: pressing a button here must not move focus or collapse it
        onMouseDown={(event) => event.preventDefault()}
        aria-label={t('annotations.highlight.bar')}
        className="pointer-events-auto flex gap-1 rounded-control bg-reader-chrome-bg/94 p-1 text-reader-chrome-text shadow-overlay"
      >
        <ChromeButton onClick={onHighlight}>{t('annotations.highlight.action')}</ChromeButton>
        <ChromeButton onClick={onHighlightWithNote}>{t('annotations.highlight.withNote')}</ChromeButton>
      </div>
    </div>
  );
}

/** The note for a new highlight. */
export function NoteSheet({
  open,
  onClose,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  onSave: (note: string | null) => void;
}) {
  const { t } = useT();
  const [text, setText] = useState('');
  return (
    <Sheet open={open} onClose={onClose} title={t('annotations.note.title')}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(text.trim() === '' ? null : text.trim());
          setText('');
        }}
      >
        <Field
          label={t('annotations.note.label')}
          value={text}
          onChange={setText}
          multiline
          rows={4}
          maxLength={HIGHLIGHT_NOTE_MAX_CHARS}
          autoFocus
        />
        <div className="flex gap-2">
          <Button type="submit" variant="secondary">
            {t('annotations.save')}
          </Button>
          <Button variant="quiet" onClick={onClose}>
            {t('annotations.cancel')}
          </Button>
        </div>
      </form>
    </Sheet>
  );
}
