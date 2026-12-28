import { Plus } from 'lucide-react';
import { useState } from 'react';
import type { CollectionSummary } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { IconButton } from '../../components/IconButton';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useMediaQuery } from '../../lib/useMediaQuery';
import { ItemMenu, type MenuAction } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { ShelfHeader } from '../shelf/ShelfHeader';
import { SmartShelvesSection } from '../smart/SmartShelvesSection';
import { CollectionForm } from './CollectionForm';
import { CoverRun, RUN_GRID } from './CoverRun';
import { DeleteCollectionDialog } from './DeleteCollectionDialog';
import { useCollectionActions, useCollections } from './hooks';

type Form = { collection?: CollectionSummary } | null;

/** /shelf/collections (DESIGN §7): each collection is a short run of its covers. Smart shelves follow in the same way. */
export default function CollectionsScreen() {
  const { t, tn } = useT();
  const toast = useToast();
  const list = useCollections();
  const { order } = useCollectionActions();
  const [form, setForm] = useState<Form>(null);
  const [deleting, setDeleting] = useState<CollectionSummary | null>(null);
  const items = list.data?.items ?? [];
  // on a phone the action is an icon at the end of the title line, so no line of its own stands before the books
  const wide = useMediaQuery('(min-width: 768px)');

  const move = (index: number, by: -1 | 1) => {
    const ids = items.map((c) => c.id);
    const [moved] = ids.splice(index, 1);
    if (moved === undefined) return;
    ids.splice(index + by, 0, moved);
    order.mutate({ collection_ids: ids });
  };

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-3 px-4 py-4 md:px-5 lg:px-8 lg:py-7">
      <ShelfHeader
        actions={
          items.length === 0 ? null : wide ? (
            <Button icon={Plus} onClick={() => setForm({})}>
              {t('collections.new')}
            </Button>
          ) : (
            <IconButton label={t('collections.new')} icon={Plus} tipAtEnd onClick={() => setForm({})} />
          )
        }
      />

      <section aria-label={t('collections.title')} className="mt-1 flex flex-col gap-3">
        {order.isError ? <ErrorState error={order.error} /> : null}

        {list.isPending ? (
          <Pending>
            <div aria-hidden="true" className={RUN_GRID}>
              {Array.from({ length: 2 }, (_, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
                <Skeleton key={i} className="h-40" />
              ))}
            </div>
          </Pending>
        ) : list.isError ? (
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        ) : items.length === 0 ? (
          <EmptyState
            title={t('collections.empty')}
            action={
              <Button icon={Plus} onClick={() => setForm({})}>
                {t('collections.new')}
              </Button>
            }
          />
        ) : (
          <ul aria-label={t('collections.list.label')} className={RUN_GRID}>
            {items.map((collection, index) => {
              const actions: MenuAction[] = [
                {
                  key: 'rename',
                  label: t('collections.menu.rename'),
                  onSelect: () => setForm({ collection }),
                },
              ];
              if (index > 0)
                actions.push({
                  key: 'earlier',
                  label: t('collections.menu.earlier'),
                  onSelect: () => move(index, -1),
                });
              if (index < items.length - 1)
                actions.push({
                  key: 'later',
                  label: t('collections.menu.later'),
                  onSelect: () => move(index, 1),
                });
              actions.push({
                key: 'delete',
                label: t('collections.menu.delete'),
                onSelect: () => setDeleting(collection),
                danger: true,
              });
              return (
                <li key={collection.id} className="min-w-0">
                  <CoverRun
                    to={`/shelf/collections/${collection.id}`}
                    name={collection.name}
                    count={tn('collections.count', collection.item_count)}
                    description={collection.description}
                    covers={collection.cover_ids.map((id) => ({ id, title: '' }))}
                    menu={
                      <ItemMenu label={t('collections.menu', { name: collection.name })} actions={actions} />
                    }
                  />
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <SmartShelvesSection />

      {form ? (
        <CollectionForm
          collection={form.collection}
          onClose={() => setForm(null)}
          onSaved={() => {
            if (!form.collection) toast.confirm(t('collections.toast.created'));
          }}
        />
      ) : null}

      <DeleteCollectionDialog collection={deleting} onClose={() => setDeleting(null)} />
    </div>
  );
}
