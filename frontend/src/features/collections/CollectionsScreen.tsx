import { Plus } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { coverUrl } from '../../api/client';
import type { CollectionSummary } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';
import { ItemMenu, type MenuAction } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { SmartShelvesSection } from '../smart/SmartShelvesSection';
import { CollectionForm } from './CollectionForm';
import { useCollectionActions, useCollections } from './hooks';

type Form = { collection?: CollectionSummary } | null;

/** /shelf/collections (DESIGN §7): a list, not a card grid. Smart shelves follow as their own section. */
export default function CollectionsScreen() {
  const { t, tn } = useT();
  const toast = useToast();
  const list = useCollections();
  const { remove, order } = useCollectionActions();
  const [form, setForm] = useState<Form>(null);
  const [deleting, setDeleting] = useState<CollectionSummary | null>(null);
  const items = list.data?.items ?? [];

  const move = (index: number, by: -1 | 1) => {
    const ids = items.map((c) => c.id);
    const [moved] = ids.splice(index, 1);
    if (moved === undefined) return;
    ids.splice(index + by, 0, moved);
    order.mutate({ collection_ids: ids });
  };

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('collections.title')}</h1>
      <ShelfSectionNav />

      <div className="flex flex-col gap-4">
        {items.length === 0 ? null : (
          <div>
            <Button icon={Plus} onClick={() => setForm({})}>
              {t('collections.new')}
            </Button>
          </div>
        )}

        {order.isError ? <ErrorState error={order.error} /> : null}

        {list.isPending ? (
          <Pending>
            <div aria-hidden="true" className="flex flex-col gap-3">
              {Array.from({ length: 3 }, (_, i) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
                <Skeleton key={i} className="h-16" />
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
          <ul
            aria-label={t('collections.list.label')}
            className="m-0 flex list-none flex-col p-0 xl:grid xl:grid-cols-2 xl:gap-x-8"
          >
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
                onSelect: () => {
                  remove.reset();
                  setDeleting(collection);
                },
                danger: true,
              });
              return (
                <li key={collection.id} className="flex items-center gap-2 border-b border-border">
                  <Link
                    to={`/shelf/collections/${collection.id}`}
                    className="flex min-h-16 min-w-0 flex-1 items-center gap-4 py-3 text-text no-underline"
                  >
                    <span className="flex min-w-0 flex-1 flex-col gap-1">
                      <span className="text-lead font-medium">
                        <bdi>{collection.name}</bdi>
                      </span>
                      <span className="text-small text-text-muted">
                        {tn('collections.count', collection.item_count)}
                      </span>
                      {collection.description ? (
                        <span dir="auto" className="line-clamp-1 text-small text-text-muted">
                          {collection.description}
                        </span>
                      ) : null}
                    </span>
                    <span aria-hidden="true" className="flex gap-1">
                      {collection.cover_ids.map((id) => (
                        <img
                          key={id}
                          src={coverUrl(id)}
                          alt=""
                          loading="lazy"
                          decoding="async"
                          draggable={false}
                          className="aspect-[2/3] w-10 rounded-cover border border-border bg-surface-sunk object-cover"
                        />
                      ))}
                    </span>
                  </Link>
                  <ItemMenu label={t('collections.menu', { name: collection.name })} actions={actions} />
                </li>
              );
            })}
          </ul>
        )}
      </div>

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

      <Dialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        title={t('collections.delete.title')}
      >
        <p className="text-body">{t('collections.delete.confirm', { name: deleting?.name ?? '' })}</p>
        {remove.isError ? <ErrorState error={remove.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={() => setDeleting(null)}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={remove.isPending}
            onClick={() =>
              deleting &&
              remove.mutate(deleting.id, {
                onSuccess: () => {
                  toast.confirm(t('collections.toast.deleted'));
                  setDeleting(null);
                },
              })
            }
          >
            {t('collections.delete.action')}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
