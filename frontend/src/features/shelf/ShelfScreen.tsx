import { useQuery } from '@tanstack/react-query';
import { Search } from 'lucide-react';
import { type CSSProperties, useEffect, useId, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { ShelfItem, ShelfList } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useNewUnits } from '../follows/useFollowSummary';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';
import { useShelfActions } from './hooks';
import { ItemMenu } from './ItemMenu';
import { Pending } from './Pending';
import { WorkTile } from './WorkTile';

const VIEWS = ['all', 'reading', 'completed', 'favorites'] as const;
const SORTS = ['recent', 'title', 'added'] as const;
type View = (typeof VIEWS)[number];
type Sort = (typeof SORTS)[number];

export default function ShelfScreen() {
  const { t } = useT();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const view = (VIEWS as readonly string[]).includes(params.get('view') ?? '')
    ? (params.get('view') as View)
    : 'all';
  const sort = (SORTS as readonly string[]).includes(params.get('sort') ?? '')
    ? (params.get('sort') as Sort)
    : 'recent';
  const q = params.get('q') ?? '';
  const [draft, setDraft] = useState(q);
  const written = useRef(q); // the q this box last put in the URL
  const filterId = useId();
  const sortId = useId();
  const [removing, setRemoving] = useState<ShelfItem | null>(null);

  const update = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v === null || v === '') next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  // A q changed from outside (a link to the shelf, back) replaces what is in the box.
  useEffect(() => {
    if (q === written.current) return;
    written.current = q;
    setDraft(q);
  }, [q]);

  // The filter box is local; the URL (and the request) follow it after a short pause.
  // biome-ignore lint/correctness/useExhaustiveDependencies: update closes over params on purpose
  useEffect(() => {
    if (draft === q) return;
    const id = setTimeout(() => {
      written.current = draft.trim();
      update({ q: draft.trim() });
    }, 300);
    return () => clearTimeout(id);
  }, [draft, q]);

  const list = useQuery({
    queryKey: keys.shelf(view, q, sort),
    queryFn: ({ signal }) =>
      api.get<ShelfList>('/api/shelf', { query: { view, sort, q: q || undefined }, signal }),
  });
  const items = list.data?.items ?? [];

  const emptyText =
    q !== '' ? t('shelf.empty.filtered', { q }) : t(`shelf.empty.${view}` as 'shelf.empty.all');

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('shelf.title')}</h1>
      <ShelfSectionNav />

      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <nav aria-label={t('shelf.view.label')} className="-mx-1 flex gap-1 overflow-x-auto">
          {VIEWS.map((v) => (
            <Link
              key={v}
              to={{ search: new URLSearchParams({ ...Object.fromEntries(params), view: v }).toString() }}
              replace
              aria-current={v === view ? 'page' : undefined}
              className={cx(
                'inline-flex min-h-11 items-center whitespace-nowrap border-b-2 px-3 no-underline',
                v === view ? 'border-text font-medium text-text' : 'border-transparent text-text-muted',
              )}
            >
              {t(`shelf.view.${v}` as 'shelf.view.all')}
            </Link>
          ))}
        </nav>
        <div className="flex items-end gap-3">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <label htmlFor={filterId} className="text-small text-text-muted">
              {t('shelf.filter.label')}
            </label>
            <div className="relative">
              <span className="pointer-events-none absolute inset-y-0 start-3 flex items-center text-text-muted">
                <Search aria-hidden="true" size={20} strokeWidth={1.75} />
              </span>
              <input
                id={filterId}
                type="search"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                className="min-h-11 w-full rounded-control border border-border-strong bg-surface-sunk ps-10 pe-3"
              />
            </div>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor={sortId} className="text-small text-text-muted">
              {t('shelf.sort.label')}
            </label>
            <select
              id={sortId}
              value={sort}
              onChange={(event) =>
                update({ sort: event.target.value === 'recent' ? null : event.target.value })
              }
              className="min-h-11 rounded-control border border-border-strong bg-surface-sunk px-3"
            >
              {SORTS.map((s) => (
                <option key={s} value={s}>
                  {t(`shelf.sort.${s}` as 'shelf.sort.recent')}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {list.isPending ? (
        <Pending>
          <div
            aria-hidden="true"
            className="grid grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-4 sm:grid-cols-[repeat(auto-fill,minmax(132px,1fr))] lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))]"
          >
            {Array.from({ length: 6 }, (_, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
              <Skeleton key={i} className="aspect-[2/3]" />
            ))}
          </div>
        </Pending>
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          title={emptyText}
          action={
            view === 'all' && q === '' ? (
              <Button onClick={() => navigate('/search')}>{t('shelf.empty.all.action')}</Button>
            ) : undefined
          }
        />
      ) : (
        <ul className="os-stagger m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(104px,1fr))] gap-x-3 gap-y-5 p-0 sm:grid-cols-[repeat(auto-fill,minmax(132px,1fr))] lg:grid-cols-[repeat(auto-fill,minmax(152px,1fr))] lg:gap-x-4">
          {items.map((item, index) => (
            <ShelfCell key={item.work.id} item={item} index={index} onRemove={() => setRemoving(item)} />
          ))}
        </ul>
      )}

      <RemoveDialog item={removing} onClose={() => setRemoving(null)} />
    </div>
  );
}

function ShelfCell({ item, index, onRemove }: { item: ShelfItem; index: number; onRemove: () => void }) {
  const { t } = useT();
  const { patch } = useShelfActions(item.work.id);
  const newUnits = useNewUnits(item.work.id);
  const { read_units: read, total_units: total } = item.progress;
  const fraction = total > 0 ? read / total : 0;
  const inProgress = read > 0 && read < total && item.entry.completed_at === null;
  return (
    <li className="relative" style={{ '--i': index } as CSSProperties}>
      <WorkTile
        to={`/works/${item.work.id}`}
        title={item.work.title}
        coverId={item.work.cover_id}
        ribbon={inProgress}
        newUnits={newUnits}
        fraction={fraction}
        progressLabel={t('shelf.progress', { read, total })}
        caption={item.work.creator ? <bdi>{item.work.creator}</bdi> : undefined}
        action={
          <ItemMenu
            label={t('shelf.item.menu', { title: item.work.title })}
            actions={[
              {
                key: 'fav',
                label: t(item.entry.is_favorite ? 'shelf.item.unfavorite' : 'shelf.item.favorite'),
                onSelect: () => patch.mutate({ is_favorite: !item.entry.is_favorite }),
              },
              {
                key: 'done',
                label: t(item.entry.completed_at ? 'shelf.item.uncomplete' : 'shelf.item.complete'),
                onSelect: () => patch.mutate({ completed: item.entry.completed_at === null }),
              },
              { key: 'remove', label: t('shelf.item.remove'), onSelect: onRemove, danger: true },
            ]}
          />
        }
      />
    </li>
  );
}

function RemoveDialog({ item, onClose }: { item: ShelfItem | null; onClose: () => void }) {
  const { t } = useT();
  const toast = useToast();
  const { remove } = useShelfActions(item?.work.id ?? '');
  return (
    <Dialog open={item !== null} onClose={onClose} title={t('shelf.remove.title')}>
      <p className="text-body">{t('shelf.remove.confirm', { title: item?.work.title ?? '' })}</p>
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          variant="danger"
          loading={remove.isPending}
          onClick={() =>
            remove.mutate(undefined, {
              onSuccess: () => {
                toast.confirm(t('shelf.toast.removed'));
                onClose();
              },
            })
          }
        >
          {t('shelf.remove.action')}
        </Button>
      </div>
    </Dialog>
  );
}
