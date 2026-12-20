import { type FormEvent, useRef, useState } from 'react';
import { ApiError } from '../../api/client';
import type { CollectionSummary } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { newOpId, useCollectionActions } from './hooks';

const NAME_MAX = 60;
const DESCRIPTION_MAX = 500;

interface CollectionFormProps {
  /** the collection being renamed; absent = a new one */
  collection?: CollectionSummary;
  onClose: () => void;
  onSaved: () => void;
}

/** The "New collection" / "Rename" sheet. Mount it only while open: its state, and the op id, start fresh each time. */
export function CollectionForm({ collection, onClose, onSaved }: CollectionFormProps) {
  const { t } = useT();
  const { create, patch } = useCollectionActions();
  const [name, setName] = useState(collection?.name ?? '');
  const [description, setDescription] = useState(collection?.description ?? '');
  // One op id per user action: a retry after a lost answer replays the first create instead of making a second.
  const opId = useRef(newOpId());
  const mutation = collection ? patch : create;
  const error = mutation.error;
  const onField =
    error instanceof ApiError && (error.code === 'NAME_TAKEN' || error.code === 'LIMIT_REACHED');

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (trimmed === '') return;
    const text = description.trim() === '' ? null : description.trim();
    const options = {
      onSuccess: () => {
        onSaved();
        onClose();
      },
    };
    if (collection) patch.mutate({ id: collection.id, body: { name: trimmed, description: text } }, options);
    else create.mutate({ op_id: opId.current, name: trimmed, description: text }, options);
  };

  return (
    <Sheet
      open
      onClose={onClose}
      title={t(collection ? 'collections.form.renameTitle' : 'collections.form.newTitle')}
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <Field
          label={t('collections.form.name')}
          value={name}
          onChange={setName}
          maxLength={NAME_MAX}
          required
          error={onField ? errorText(error, t) : null}
        />
        <Field
          label={t('collections.form.description')}
          value={description}
          onChange={setDescription}
          maxLength={DESCRIPTION_MAX}
          multiline
          rows={3}
        />
        {error && !onField ? <ErrorState error={error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary" loading={mutation.isPending} disabled={name.trim() === ''}>
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Sheet>
  );
}
