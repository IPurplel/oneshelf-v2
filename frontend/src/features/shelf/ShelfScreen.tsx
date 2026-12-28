import { useQuery } from '@tanstack/react-query';
import { ArrowUpDown, Search } from 'lucide-react';
import { type CSSProperties, memo, useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { ShelfItem, ShelfList } from '../../api/types';
import { useToast } from '../../app/toast';
import { BookTile } from '../../components/BookTile';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { COVER_GRID } from '../../components/coverGrid';
import { Dialog } from '../../components/Dialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { IconButton } from '../../components/IconButton';
import { SearchField } from '../../components/SearchField';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useMediaQuery } from '../../lib/useMediaQuery';
import { useNewUnits } from '../follows/useFollowSummary';
import { useShelfActions } from './hooks';
import { ItemMenu } from './ItemMenu';
import { Pending } from './Pending';
import { ShelfHeader } from './ShelfHeader';
import { tileCaption } from './tileCaption';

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
  // On a phone the search field takes a line only while it is open (or holds a word), behind an icon in the header, and
  // the sort is an icon at the end of the views; wider screens show the field, with the sort and its choice beside it.
  const wide = useMediaQuery('(min-width: 768px)');
  const [opened, setOpened] = useState(false);
  const searching = opened || draft !== ''; // the draft starts as, and follows, the URL's q
  const field = useRef<HTMLInputElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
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
  // biome-ignore lint/correctness/useExhaustiveDependencies: `update` is new on every render; `params` is what it reads
  useEffect(() => {
    if (draft.trim() === q) return;
    const id = setTimeout(() => {
      written.current = draft.trim();
      update({ q: draft.trim() });
    }, 300);
    return () => clearTimeout(id);
  }, [draft, q, params]);

  useEffect(() => {
    if (opened) field.current?.focus();
  }, [opened]);

  const clearSearch = () => {
    written.current = '';
    setDraft('');
    if (q !== '') update({ q: null });
  };
  const closeSearch = () => {
    clearSearch();
    setOpened(false);
    toggle.current?.focus();
  };

  const list = useQuery({
    queryKey: keys.shelf(view, q, sort),
    queryFn: ({ signal }) =>
      api.get<ShelfList>('/api/shelf', { query: { view, sort, q: q || undefined }, signal }),
  });
  const items = list.data?.items ?? [];
  const sortSelect = (
    <SortSelect
      compact={!wide}
      value={sort}
      onChange={(next) => update({ sort: next === 'recent' ? null : next })}
    />
  );

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-3 px-4 py-4 md:px-5 lg:px-8 lg:py-7">
      <ShelfHeader
        actions={
          wide ? null : (
            <IconButton
              ref={toggle}
              label={t('shelf.search.open')}
              icon={Search}
              aria-expanded={searching}
              className={cx(searching && 'bg-fill')}
              onClick={() => (searching ? closeSearch() : setOpened(true))}
            />
          )
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        {/* biome-ignore lint/a11y/useSemanticElements: a fieldset would add a box and a legend around four chips */}
        <div
          role="group"
          aria-label={t('shelf.view.label')}
          className="-m-1 flex min-w-0 flex-1 gap-1.5 overflow-x-auto p-1 [scrollbar-width:none] *:shrink-0 sm:gap-2 md:flex-none"
        >
          {VIEWS.map((v) => (
            <Chip
              key={v}
              label={t(`shelf.view.${v}` as 'shelf.view.all')}
              selected={v === view}
              onToggle={() => update({ view: v === 'all' ? null : v })}
            />
          ))}
        </div>
        {wide ? null : sortSelect}
        <SearchField
          ref={field}
          label={t('shelf.filter.label')}
          clearLabel={t('shelf.search.clear')}
          value={draft}
          onChange={setDraft}
          onKeyDown={(event) => {
            if (event.key === 'Escape') closeSearch();
          }}
          className={cx(
            'w-full md:ms-auto md:w-auto md:min-w-40 md:max-w-72 md:flex-1',
            !wide && !searching && 'hidden',
          )}
        />
        {wide ? sortSelect : null}
      </div>

      {list.isPending ? (
        <Pending>
          <div aria-hidden="true" className={COVER_GRID}>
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
          title={q !== '' ? t('shelf.empty.filtered', { q }) : t(`shelf.empty.${view}` as 'shelf.empty.all')}
          action={
            q !== '' ? (
              <Button
                onClick={() => {
                  clearSearch();
                  setOpened(true); // this button goes away: the field takes the focus
                  field.current?.focus();
                }}
              >
                {t('shelf.search.clear')}
              </Button>
            ) : view !== 'all' ? (
              <Button onClick={() => update({ view: null })}>{t('shelf.empty.showAll')}</Button>
            ) : (
              <Button onClick={() => navigate('/search')}>{t('shelf.empty.all.action')}</Button>
            )
          }
        />
      ) : (
        <ShelfGrid items={items} onRemove={setRemoving} />
      )}

      <RemoveDialog item={removing} onClose={() => setRemoving(null)} />
    </div>
  );
}

/** The sort: a native select, so the phone brings its own picker and a screen reader hears the choice. `compact` (a phone,
 * and any window under 360 px) shows only the icon; otherwise the choice is written beside it. */
function SortSelect({
  value,
  onChange,
  compact,
}: {
  value: Sort;
  onChange: (value: Sort) => void;
  compact: boolean;
}) {
  const { t } = useT();
  return (
    <span className="relative inline-flex shrink-0 items-center">
      <span
        className={cx(
          'pointer-events-none absolute flex text-text',
          compact ? 'inset-0 items-center justify-center' : 'start-3',
        )}
      >
        <ArrowUpDown aria-hidden="true" size={20} strokeWidth={1.75} />
      </span>
      <select
        aria-label={t('shelf.sort.label')}
        value={value}
        onChange={(event) => onChange(event.target.value as Sort)}
        className={cx(
          'min-h-11 cursor-pointer appearance-none rounded-control bg-fill text-small font-medium hover:bg-fill-strong',
          compact ? 'w-11 text-transparent' : 'field-sizing-content ps-10 pe-3 text-text',
        )}
      >
        {SORTS.map((s) => (
          <option key={s} value={s} className="bg-surface text-text">
            {t(`shelf.sort.${s}` as 'shelf.sort.recent')}
          </option>
        ))}
      </select>
    </span>
  );
}

/** A shelf longer than this draws only the books near the screen and skips the entrance animation. */
const LONG_SHELF = 60;
/** The paint reaches the gap's half each side (the board); the last book's board runs to the page's side and an open menu
 * leaves its cell, so those two are always drawn. */
const OFF_SCREEN =
  '[content-visibility:auto] [contain-intrinsic-size:auto_16rem] [overflow-clip-margin:20px] last:[content-visibility:visible] has-aria-expanded:[content-visibility:visible]';

/** Kept apart from the screen so that typing in the search box does not redraw hundreds of books. */
const ShelfGrid = memo(function ShelfGrid({
  items,
  onRemove,
}: {
  items: ShelfItem[];
  onRemove: (item: ShelfItem) => void;
}) {
  const long = items.length > LONG_SHELF;
  return (
    <ul className={cx(!long && 'os-stagger', COVER_GRID)}>
      {items.map((item, index) => (
        <ShelfCell key={item.work.id} item={item} index={index} long={long} onRemove={onRemove} />
      ))}
    </ul>
  );
});

function ShelfCell({
  item,
  index,
  long,
  onRemove,
}: {
  item: ShelfItem;
  index: number;
  long: boolean;
  onRemove: (item: ShelfItem) => void;
}) {
  const { t } = useT();
  const { patch } = useShelfActions(item.work.id);
  const newUnits = useNewUnits(item.work.id);
  const { read_units: read, total_units: total } = item.progress;
  const fraction = total > 0 ? read / total : 0;
  return (
    <li
      className={cx('relative has-aria-expanded:z-(--layer-overlay)', long && OFF_SCREEN)}
      style={{ '--i': index } as CSSProperties}
    >
      <BookTile
        to={`/works/${item.work.id}`}
        title={item.work.title}
        coverId={item.work.cover_id}
        newUnits={newUnits}
        fraction={fraction}
        progressLabel={t('shelf.progress', { read, total })}
        caption={tileCaption(item.work, t)}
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
              { key: 'remove', label: t('shelf.item.remove'), onSelect: () => onRemove(item), danger: true },
            ]}
          />
        }
      />
      {patch.isError ? <ErrorState error={patch.error} className="mt-2" /> : null}
    </li>
  );
}

function RemoveDialog({ item, onClose }: { item: ShelfItem | null; onClose: () => void }) {
  const { t } = useT();
  const toast = useToast();
  const { remove } = useShelfActions(item?.work.id ?? '');
  const close = () => {
    remove.reset(); // an old failure must not greet the next removal
    onClose();
  };
  return (
    <Dialog open={item !== null} onClose={close} title={t('shelf.remove.title')}>
      <p className="text-body">{t('shelf.remove.confirm', { title: item?.work.title ?? '' })}</p>
      {remove.isError ? <ErrorState error={remove.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={close}>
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
