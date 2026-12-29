import { useQueries } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useState } from 'react';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { SmartShelf, SmartShelfItems } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { SectionHeader } from '../../components/SectionHeader';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { CoverRun, RUN_GRID } from '../collections/CoverRun';
import { ItemMenu } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { useSmartMutations, useSmartShelves } from './hooks';
import { SmartShelfEditor } from './SmartShelfEditor';

/** How many covers stand for a shelf. */
const RUN_COVERS = 4;

/** The smart shelves under the collections (DESIGN §7 "Collections"), shown the same way: a short run of what matches now.
 * With none, one quiet sentence and one button, so it weighs less than the collections above. */
export function SmartShelvesSection() {
  const { t, tn } = useT();
  const list = useSmartShelves();
  const { order } = useSmartMutations();
  const [editing, setEditing] = useState<SmartShelf | 'new' | null>(null);
  const shelves = list.data?.items ?? [];
  const counts = useQueries({
    queries: shelves.map((s) => ({
      queryKey: keys.smartShelves.short(s.id),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        api.get<SmartShelfItems>(`/api/smart-shelves/${s.id}/items`, {
          query: { limit: RUN_COVERS },
          signal,
        }),
    })),
  });

  const move = (index: number, step: number) => {
    const ids = shelves.map((s) => s.id);
    const target = index + step;
    if (target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target] as string, ids[index] as string];
    order.mutate(ids);
  };

  const create = (
    <Button icon={Plus} onClick={() => setEditing('new')}>
      {t('smart.new')}
    </Button>
  );

  return (
    <section aria-labelledby="smart-shelves-heading" className="mt-8 flex flex-col gap-3">
      <SectionHeader
        id="smart-shelves-heading"
        title={t('smart.title')}
        action={shelves.length > 0 ? create : null}
      />

      {list.isPending ? (
        <Pending>
          <div aria-hidden="true" className={RUN_GRID}>
            <Skeleton className="h-40" />
            <Skeleton className="h-40" />
          </div>
        </Pending>
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : shelves.length === 0 ? (
        <div className="flex max-w-prose flex-col items-start gap-3">
          <p className="m-0 text-body text-text-muted">{t('smart.empty')}</p>
          {create}
        </div>
      ) : (
        <ul className={RUN_GRID}>
          {shelves.map((shelf, index) => {
            const items = counts[index]?.data;
            const count = items
              ? items.truncated
                ? t('smart.row.truncated', { n: items.total })
                : tn('smart.row.count', items.total)
              : null;
            return (
              <li key={shelf.id} className="min-w-0">
                <CoverRun
                  to={`/shelf/smart/${shelf.id}`}
                  name={shelf.name}
                  count={count}
                  covers={(items?.items ?? []).map(({ work }) => ({ id: work.cover_id, title: work.title }))}
                  menu={
                    <ItemMenu
                      label={t('smart.row.menu', { name: shelf.name })}
                      tipAtEnd
                      actions={[
                        { key: 'edit', label: t('smart.edit'), onSelect: () => setEditing(shelf) },
                        ...(index > 0
                          ? [
                              {
                                key: 'earlier',
                                label: t('smart.moveEarlier'),
                                onSelect: () => move(index, -1),
                              },
                            ]
                          : []),
                        ...(index < shelves.length - 1
                          ? [{ key: 'later', label: t('smart.moveLater'), onSelect: () => move(index, 1) }]
                          : []),
                      ]}
                    />
                  }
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
