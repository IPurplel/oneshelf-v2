import { type FormEvent, useRef, useState } from 'react';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { newOpId, useCreateAndAdd, useToggleMembership, useWorkCollections } from './hooks';

/** Sheet of toggle chips, one per collection (E80 `?work_id=`), plus a field that creates one and adds the work. */
export function AddToCollectionSheet({
  workId,
  open,
  onClose,
}: {
  workId: string;
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useT();
  const list = useWorkCollections(workId);
  const toggle = useToggleMembership(workId);
  const create = useCreateAndAdd(workId);
  const [name, setName] = useState('');
  /** the op id of the action in flight; reused when the same name is retried */
  const attempt = useRef<{ name: string; id: string } | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    if (attempt.current?.name !== trimmed) attempt.current = { name: trimmed, id: newOpId() };
    create.mutate(
      { name: trimmed, opId: attempt.current.id },
      {
        onSuccess: () => {
          attempt.current = null;
          setName('');
        },
      },
    );
  };

  const items = list.data?.items ?? [];
  return (
    <Sheet open={open} onClose={onClose} title={t('organise.collections.sheet.title')}>
      {list.isError ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : null}
      {list.isSuccess && items.length === 0 ? (
        <p className="text-body text-text-muted">{t('organise.collections.sheet.empty')}</p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {items.map((c) => (
          <Chip
            key={c.id}
            label={c.name}
            className="max-w-full wrap-anywhere py-1"
            selected={Boolean(c.has_work)}
            onToggle={() => toggle.mutate({ collectionId: c.id, member: !c.has_work })}
          />
        ))}
      </div>
      {toggle.isError ? (
        <p role="alert" className="text-small text-danger">
          {errorText(toggle.error, t)}
        </p>
      ) : null}
      <form onSubmit={submit} className="flex flex-col gap-3">
        <Field
          label={t('organise.collections.new')}
          value={name}
          onChange={(v) => {
            setName(v);
            if (create.isError) create.reset();
          }}
          maxLength={60}
          error={create.isError ? errorText(create.error, t) : null}
        />
        {/* the sheet's one primary button, once there is a name to create */}
        <Button
          type="submit"
          variant={name.trim() ? 'primary' : 'secondary'}
          loading={create.isPending}
          disabled={!name.trim()}
        >
          {t('organise.collections.create')}
        </Button>
      </form>
      <Button variant="quiet" onClick={onClose}>
        {t('common.close')}
      </Button>
    </Sheet>
  );
}
