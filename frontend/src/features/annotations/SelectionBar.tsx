import { useEffect, useState } from 'react';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { ChromeButton } from '../reader/ChromeControls';
import { HIGHLIGHT_NOTE_MAX_CHARS, HIGHLIGHT_QUOTE_MAX_CHARS } from './constants';

/**
 * The small action bar above an EPUB text selection, in the chrome colours (DESIGN §7). Positioned in the
 * parent document from the selection's rectangle; centred horizontally so it never needs a physical side.
 */
export function SelectionBar({
  top,
  tooLong = false,
  onHighlight,
  onHighlightWithNote,
}: {
  top: number;
  /** the passage is over the server's limit: said here, where the reader pressed */
  tooLong?: boolean;
  onHighlight: () => void;
  onHighlightWithNote: () => void;
}) {
  const { t, formatNumber } = useT();
  return (
    <div
      style={{ top }}
      className="pointer-events-none fixed inset-x-0 z-(--layer-reader-chrome) flex flex-col items-center gap-1 px-4"
    >
      <div
        role="toolbar"
        // keep the selection alive: pressing a button here must not move focus or collapse it
        onMouseDown={(event) => event.preventDefault()}
        aria-label={t('annotations.highlight.bar')}
        className="pointer-events-auto flex items-center gap-1 rounded-control bg-reader-chrome-bg p-1 text-reader-chrome-text shadow-overlay"
      >
        {/* 44 px and no taller: the bar is placed 56 px above the words, and must not lie over them */}
        <ChromeButton variant="quiet" className="min-h-11!" onClick={onHighlight}>
          {t('annotations.highlight.action')}
        </ChromeButton>
        <span aria-hidden="true" className="h-6 w-px bg-reader-chrome-muted/60" />
        <ChromeButton variant="quiet" className="min-h-11!" onClick={onHighlightWithNote}>
          {t('annotations.highlight.withNote')}
        </ChromeButton>
      </div>
      <p
        role="status"
        className={
          tooLong
            ? 'rounded-control bg-reader-chrome-bg px-3 py-2 text-small text-reader-chrome-text shadow-overlay'
            : 'sr-only'
        }
      >
        {tooLong
          ? t('annotations.highlight.tooLong', { max: formatNumber(HIGHLIGHT_QUOTE_MAX_CHARS) })
          : null}
      </p>
    </div>
  );
}

/** The note for a new highlight. */
export function NoteSheet({
  open,
  onClose,
  onSave,
  saving = false,
  error = null,
}: {
  open: boolean;
  onClose: () => void;
  /** the sheet stays open, with the text, until the caller closes it after a successful save */
  onSave: (note: string | null) => void;
  saving?: boolean;
  error?: unknown;
}) {
  const { t } = useT();
  const [text, setText] = useState('');
  // a saved or cancelled note must not turn up on the next highlight
  useEffect(() => {
    if (!open) setText('');
  }, [open]);
  return (
    <Sheet open={open} onClose={onClose} title={t('annotations.note.title')}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(text.trim() === '' ? null : text.trim());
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
        {error ? <ErrorState error={error} /> : null}
        <div className="flex gap-2">
          <Button type="submit" variant="secondary" loading={saving}>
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
