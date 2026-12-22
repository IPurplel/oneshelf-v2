import { useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router';
import { keys } from '../../api/keys';
import type { CollectionItem } from '../../api/types';
import { useToast } from '../../app/toast';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';
import { useShelfActions } from '../shelf/hooks';
import { ItemMenu, type MenuAction } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { WorkTile } from '../shelf/WorkTile';
import { useCollection, useCollectionItemActions } from './hooks';

/** /shelf/collections/:collectionId (DESIGN §7): the shelf grid of the members. Hidden members are one muted line. */
export default function CollectionScreen() {
  const { t, tn } = useT();
  const { collectionId = '' } = useParams();
  const query = useCollection(collectionId);
  const { remove, order } = useCollectionItemActions(collectionId);
  const toast = useToast();
  const data = query.data;

  const move = (index: number, by: -1 | 1) => {
    if (!data) return;
    const ids = data.items.map((i) => i.work.id);
    const [moved] = ids.splice(index, 1);
    if (moved === undefined) return;
    ids.splice(index + by, 0, moved);
    order.mutate({ work_ids: ids });
  };

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <h1 className="text-title-2 font-semibold">
        <bdi>{data?.name ?? t('collections.title')}</bdi>
      </h1>
      <ShelfSectionNav />
      {data?.description ? (
        <p dir="auto" className="max-w-prose text-body text-text-muted">
          {data.description}
        </p>
      ) : null}

      {order.isError ? <ErrorState error={order.error} /> : null}
      {remove.isError ? <ErrorState error={remove.error} /> : null}

      {query.isPending ? (
        <Pending>
          <div
            aria-hidden="true"
            className="grid grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-4 lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))]"
          >
            {Array.from({ length: 6 }, (_, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
              <Skeleton key={i} className="aspect-[2/3]" />
            ))}
          </div>
        </Pending>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : (
        <>
          {data && data.items.length === 0 ? <EmptyState title={t('collections.detail.empty')} /> : null}
          {data && data.items.length > 0 ? (
            <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-x-3 gap-y-5 p-0 lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))] lg:gap-x-4">
              {data.items.map((item, index) => (
                <MemberCell
                  key={item.work.id}
                  item={item}
                  first={index === 0}
                  last={index === data.items.length - 1}
                  onMove={(by) => move(index, by)}
                  onRemove={() =>
                    remove.mutate(item.work.id, {
                      onSuccess: () => toast.confirm(t('collections.toast.removed')),
                    })
                  }
                />
              ))}
            </ul>
          ) : null}
          {data && data.hidden_count > 0 ? (
            <p className="text-small text-text-muted">{tn('collections.detail.hidden', data.hidden_count)}</p>
          ) : null}
        </>
      )}
    </div>
  );
}

interface MemberCellProps {
  item: CollectionItem;
  first: boolean;
  last: boolean;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}

function MemberCell({ item, first, last, onMove, onRemove }: MemberCellProps) {
  const { t } = useT();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { add } = useShelfActions(item.work.id);
  const { read_units: read, total_units: total } = item.progress;
  const actions: MenuAction[] = [];
  if (!first)
    actions.push({ key: 'earlier', label: t('collections.item.earlier'), onSelect: () => onMove(-1) });
  if (!last) actions.push({ key: 'later', label: t('collections.item.later'), onSelect: () => onMove(1) });
  actions.push({ key: 'remove', label: t('collections.item.remove'), onSelect: onRemove });
  if (!item.on_shelf)
    actions.push({
      key: 'shelf',
      label: t('collections.item.addShelf'),
      onSelect: () =>
        add.mutate(undefined, {
          onSuccess: () => {
            // the detail's `on_shelf` and the smart shelves' `on_shelf` filter both change (plan §4.6)
            queryClient.invalidateQueries({ queryKey: keys.collections.all });
            queryClient.invalidateQueries({ queryKey: keys.smartShelves.all });
            toast.confirm(t('collections.toast.addedShelf'));
          },
        }),
    });
  return (
    <li>
      <WorkTile
        to={`/works/${item.work.id}`}
        title={item.work.title}
        coverId={item.work.cover_id}
        ribbon={read > 0 && read < total}
        fraction={total > 0 ? read / total : 0}
        progressLabel={t('shelf.progress', { read, total })}
        caption={item.work.creator ? <bdi>{item.work.creator}</bdi> : undefined}
        action={<ItemMenu label={t('collections.item.menu', { title: item.work.title })} actions={actions} />}
      />
    </li>
  );
}
