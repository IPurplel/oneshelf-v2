import { useQueries } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { SmartShelf, SmartShelfItems } from '../../api/types';
import { Button } from '../../components/Button';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { ItemMenu } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { useSmartMutations, useSmartShelves } from './hooks';
import { SmartShelfEditor } from './SmartShelfEditor';

/** The smart-shelf list shown under the collections (DESIGN §7 "Collections"): rows, not cards. */
export function SmartShelvesSection() {
  const { t, tn } = useT();
  const list = useSmartShelves();
  const { order } = useSmartMutations();
  const [editing, setEditing] = useState<SmartShelf | 'new' | null>(null);
  const shelves = list.data?.items ?? [];
  const counts = useQueries({
    queries: shelves.map((s) => ({
      queryKey: keys.smartShelves.items(s.id),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        api.get<SmartShelfItems>(`/api/smart-shelves/${s.id}/items`, { signal }),
    })),
  });

  const move = (index: number, step: number) => {
    const ids = shelves.map((s) => s.id);
    const target = index + step;
    if (target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target] as string, ids[index] as string];
    order.mutate(ids);
  };

  return (
    <section aria-labelledby="smart-shelves-heading" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="smart-shelves-heading" className="text-title-3 font-semibold">
          {t('smart.title')}
        </h2>
        <Button onClick={() => setEditing('new')}>{t('smart.new')}</Button>
      </div>

      {list.isPending ? (
        <Pending>
          <div aria-hidden="true" className="flex flex-col gap-2">
            <Skeleton className="h-16" />
            <Skeleton className="h-16" />
          </div>
        </Pending>
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : shelves.length === 0 ? (
        <EmptyState title={t('smart.empty.title')} body={t('smart.empty.body')} />
      ) : (
        <ul className="m-0 flex list-none flex-col p-0 xl:grid xl:grid-cols-2 xl:gap-x-8">
          {shelves.map((shelf, index) => {
            const items = counts[index]?.data;
            const count = items
              ? items.truncated
                ? t('smart.row.truncated', { n: items.items.length })
                : tn('smart.row.count', items.items.length)
              : null;
            return (
              <li key={shelf.id} className="flex items-center gap-2 border-b border-border">
                <Link
                  to={`/shelf/smart/${shelf.id}`}
                  className="flex min-h-16 min-w-0 flex-1 flex-col justify-center gap-1 py-3 text-text no-underline"
                >
                  <span className="truncate text-lead font-medium">
                    <bdi>{shelf.name}</bdi>
                  </span>
                  {count ? <span className="text-small text-text-muted">{count}</span> : null}
                </Link>
                <ItemMenu
                  label={t('smart.row.menu', { name: shelf.name })}
                  actions={[
                    { key: 'edit', label: t('smart.edit'), onSelect: () => setEditing(shelf) },
                    ...(index > 0
                      ? [{ key: 'earlier', label: t('smart.moveEarlier'), onSelect: () => move(index, -1) }]
                      : []),
                    ...(index < shelves.length - 1
                      ? [{ key: 'later', label: t('smart.moveLater'), onSelect: () => move(index, 1) }]
                      : []),
                  ]}
                />
              </li>
            );
          })}
        </ul>
      )}
      {order.isError ? <ErrorState error={order.error} /> : null}

      <SmartShelfEditor
        open={editing !== null}
        onClose={() => setEditing(null)}
        shelf={editing === 'new' ? null : editing}
      />
    </section>
  );
}
