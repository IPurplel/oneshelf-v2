import type { CollectionSummary } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { useCollectionActions } from './hooks';

/** Asks before a collection is deleted and says that its works stay. Null = closed. */
export function DeleteCollectionDialog({
  collection,
  onClose,
  onDeleted,
}: {
  collection: Pick<CollectionSummary, 'id' | 'name'> | null;
  onClose: () => void;
  onDeleted?: () => void;
}) {
  const { t } = useT();
  const toast = useToast();
  const { remove } = useCollectionActions();
  const close = () => {
    remove.reset(); // an old failure must not greet the next deletion
    onClose();
  };
  return (
    <Dialog open={collection !== null} onClose={close} title={t('collections.delete.title')}>
      <p className="text-body">{t('collections.delete.confirm', { name: collection?.name ?? '' })}</p>
      {remove.isError ? <ErrorState error={remove.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={close}>
          {t('common.cancel')}
        </Button>
        <Button
          variant="danger"
          loading={remove.isPending}
          onClick={() =>
            collection &&
            remove.mutate(collection.id, {
              onSuccess: () => {
                toast.confirm(t('collections.toast.deleted'));
                close();
                onDeleted?.();
              },
            })
          }
        >
          {t('collections.delete.action')}
        </Button>
      </div>
    </Dialog>
  );
}
