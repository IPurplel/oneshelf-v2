import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link, useBlocker, useParams } from 'react-router';
import { ApiError } from '../../api/client';
import type { Note } from '../../api/types';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { Pending } from '../shelf/Pending';
import { useWork } from '../work/hooks';
import { fetchNote, useNote, useSaveNote } from './hooks';

interface Conflict {
  mine: string;
  theirs: Note;
}

/** /works/:workId/note: one private note per work (E88), saved against its revision. */
export default function NoteScreen() {
  const { workId = '' } = useParams();
  const { t } = useT();
  const queryClient = useQueryClient();
  const work = useWork(workId);
  const note = useNote(workId);
  const save = useSaveNote(workId);

  const [draft, setDraft] = useState<string | null>(null);
  /** the stored note the draft started from; a save is checked against its revision */
  const [base, setBase] = useState({ text: '', revision: 0 });
  const [saved, setSaved] = useState(false);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [copy, setCopy] = useState<string | null>(null);

  // the stored note fills the field; a newer one (another device) replaces it only while nothing was typed
  useEffect(() => {
    if (!note.data || note.data.revision === base.revision) {
      if (draft === null && note.data) setDraft(note.data.text);
      return;
    }
    if (draft !== null && draft !== base.text) return;
    setDraft(note.data.text);
    setBase({ text: note.data.text, revision: note.data.revision });
  }, [note.data, draft, base]);

  const draftDirty = draft !== null && draft !== base.text;
  // the person's own text kept in the copy field after "Load the newer note" is unsaved too
  const dirty = draftDirty || (copy !== null && copy.trim() !== '');

  const blocker = useBlocker(dirty);
  useEffect(() => {
    if (!dirty) return;
    const guard = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty]);

  const put = (text: string, baseRevision: number) => {
    setSaved(false);
    save.mutate(
      { text, base_revision: baseRevision },
      {
        onSuccess: (data) => {
          setBase({ text: data.text, revision: data.revision });
          setDraft((now) => (now === text ? data.text : now));
          setConflict(null);
          setSaved(true);
        },
        onError: async (error) => {
          if (error instanceof ApiError && error.code === 'EDIT_CONFLICT') {
            try {
              const theirs = await fetchNote(queryClient, workId);
              setConflict({ mine: text, theirs });
            } catch {
              // the refetch failed: the save error below tells the person what to do
            }
          }
        },
      },
    );
  };

  const loadNewer = () => {
    if (!conflict) return;
    setCopy(conflict.mine);
    setDraft(conflict.theirs.text);
    setBase({ text: conflict.theirs.text, revision: conflict.theirs.revision });
    setConflict(null);
    setSaved(true);
  };
  const keepMine = () => {
    if (!conflict) return;
    const { mine, theirs } = conflict;
    put(mine, theirs.revision);
  };

  const title = work.data?.title;
  return (
    <div className="mx-auto flex w-full max-w-180 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <div className="flex flex-col gap-1">
        <h1 className="text-title-2 font-semibold">{t('note.title')}</h1>
        {title ? (
          <Link to={`/works/${workId}`} className="w-fit underline underline-offset-3">
            {t('note.back', { title })}
          </Link>
        ) : null}
      </div>

      {note.isPending ? (
        <Pending>
          <Skeleton className="h-48 w-full" />
        </Pending>
      ) : null}
      {note.isError ? <ErrorState error={note.error} onRetry={() => note.refetch()} /> : null}

      {draft !== null ? (
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (draftDirty) put(draft, base.revision);
          }}
        >
          <Field
            label={t('note.field')}
            hint={t('note.hint')}
            value={draft}
            onChange={(v) => {
              setDraft(v);
              setSaved(false);
            }}
            multiline
            rows={14}
            maxLength={20000}
            className="[&_textarea]:font-read [&_textarea]:text-lead"
            error={save.isError && !conflict ? errorText(save.error, t) : null}
          />
          {copy !== null ? (
            <Field label={t('note.conflict.copy')} value={copy} onChange={setCopy} multiline rows={5} />
          ) : null}
          <div className="flex items-center gap-4">
            <Button type="submit" variant="primary" loading={save.isPending} disabled={!draftDirty}>
              {t('note.save')}
            </Button>
            <p role="status" className="text-small text-text-muted">
              {saved && !draftDirty ? t('note.saved') : ''}
            </p>
          </div>
        </form>
      ) : null}

      <Dialog
        open={conflict !== null}
        onClose={() => setConflict(null)}
        title={t('note.conflict.title')}
        description={t('note.conflict.body')}
      >
        <p
          dir="auto"
          className="max-h-40 overflow-auto whitespace-pre-line rounded-control bg-surface-sunk p-3 font-read"
        >
          {conflict?.theirs.text}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button onClick={loadNewer}>{t('note.conflict.load')}</Button>
          <Button onClick={keepMine}>{t('note.conflict.keep')}</Button>
        </div>
      </Dialog>

      <Dialog
        open={blocker.state === 'blocked'}
        onClose={() => blocker.reset?.()}
        title={t('note.leave.title')}
        description={t('note.leave.body')}
      >
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => blocker.reset?.()}>
            {t('note.leave.stay')}
          </Button>
          <Button variant="quiet" onClick={() => blocker.proceed?.()}>
            {t('note.leave.go')}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
