import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BellOff, CircleAlert } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type {
  FollowCheckRequested,
  FollowItem,
  FollowList,
  FollowRemoved,
  FollowWrite,
} from '../../api/types';
import { useToast } from '../../app/toast';
import { Badge } from '../../components/Badge';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { sourceDisplayName, sourceRemoved } from '../../lib/sourceName';
import { useSources } from '../search/hooks';
import { ItemMenu } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { UpdatesHeader } from '../updates/UpdatesHeader';

/** E60 list of the profile's follows, with notify toggle (E62), check now (E69) and unfollow + undo (E63/E64). */
export default function FollowingScreen() {
  const { t } = useT();
  const navigate = useNavigate();
  const list = useQuery({
    queryKey: keys.follows.list,
    queryFn: ({ signal }) => api.get<FollowList>('/api/follows', { signal }),
  });
  const items = list.data?.items ?? [];
  const [removed, setRemoved] = useState<readonly RemovedRow[]>([]);
  const showRows = items.length > 0 || removed.length > 0;

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <UpdatesHeader here="/following" />

      {list.isPending ? (
        <Pending>
          <div aria-hidden="true" className="flex flex-col gap-3">
            {Array.from({ length: 4 }, (_, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: static placeholders
              <Skeleton key={i} className="h-21 w-full" />
            ))}
          </div>
        </Pending>
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => list.refetch()} />
      ) : !showRows ? (
        <EmptyState
          title={t('following.empty.title')}
          action={<Button onClick={() => navigate('/search')}>{t('following.empty.action')}</Button>}
        />
      ) : (
        <FollowRows items={items} removed={removed} setRemoved={setRemoved} />
      )}
    </div>
  );
}

/**
 * `undo_until` comes from E63's body; if it is missing, E64 still accepts the restore
 * for 10 minutes (plan §2), which is the window the row is kept for.
 */
const FALLBACK_UNDO_MS = 10 * 60_000;

/** An unfollowed row kept (with its title) until the server's undo window ends (plan §2). */
interface RemovedRow {
  item: FollowItem;
  until: number;
}

function FollowRows({
  items,
  removed,
  setRemoved,
}: {
  items: FollowItem[];
  removed: readonly RemovedRow[];
  setRemoved: (update: (prev: readonly RemovedRow[]) => readonly RemovedRow[]) => void;
}) {
  const { t } = useT();
  const toast = useToast();
  const queryClient = useQueryClient();
  const sources = useSources();
  const [throttled, setThrottled] = useState<ReadonlySet<string>>(new Set());
  const [errors, setErrors] = useState<Readonly<Record<string, unknown>>>({});
  const refresh = () => queryClient.invalidateQueries({ queryKey: keys.follows.all });
  const setError = (trackId: string, error: unknown) => setErrors((prev) => ({ ...prev, [trackId]: error }));
  const clearError = (trackId: string) =>
    setErrors((prev) => {
      if (!(trackId in prev)) return prev;
      const { [trackId]: _gone, ...rest } = prev;
      return rest;
    });

  // Drop each removed row when its undo window ends.
  useEffect(() => {
    if (removed.length === 0) return;
    const next = Math.min(...removed.map((r) => r.until));
    const timer = setTimeout(
      () => setRemoved((prev) => prev.filter((r) => r.until > Date.now())),
      Math.max(0, next - Date.now()) + 5,
    );
    return () => clearTimeout(timer);
  }, [removed, setRemoved]);

  const write = useMutation({
    mutationFn: ({ trackId, body }: { trackId: string; body: FollowWrite }) =>
      api.put<FollowItem>(`/api/follows/${trackId}`, body),
    onMutate: ({ trackId }) => clearError(trackId),
    onError: (error, { trackId }) => setError(trackId, error),
    onSuccess: refresh,
  });
  const restore = useMutation({
    mutationFn: (trackId: string) => api.post<FollowItem>(`/api/follows/${trackId}/restore`),
    onMutate: (trackId) => clearError(trackId),
    onError: (error, trackId) => setError(trackId, error),
    onSuccess: (_data, trackId) => setRemoved((prev) => prev.filter((r) => r.item.track_id !== trackId)),
    onSettled: refresh,
  });
  const unfollow = useMutation({
    mutationFn: ({ item }: { item: FollowItem }) =>
      api.del<FollowRemoved | undefined>(`/api/follows/${item.track_id}`),
    onMutate: ({ item }) => clearError(item.track_id),
    onError: (error, { item }) => setError(item.track_id, error),
    onSuccess: (result, { item }) => {
      const given = Date.parse(result?.undo_until ?? '');
      const until = Number.isFinite(given) ? given : Date.now() + FALLBACK_UNDO_MS;
      if (until > Date.now())
        setRemoved((prev) => [...prev.filter((r) => r.item.track_id !== item.track_id), { item, until }]);
      toast.confirm(t('follows.toast.unfollowed'), {
        action: { label: t('follows.toast.undo'), onClick: () => restore.mutate(item.track_id) },
      });
      return refresh();
    },
  });
  const check = useMutation({
    mutationFn: (trackId: string) => api.post<FollowCheckRequested>(`/api/follows/${trackId}/check`),
    onMutate: (trackId) => clearError(trackId),
    onError: (error, trackId) => setError(trackId, error),
    onSuccess: (result, trackId) => {
      setThrottled((prev) => {
        const next = new Set(prev);
        if (result.queued) next.delete(trackId);
        else next.add(trackId);
        return next;
      });
      if (result.queued) toast.confirm(t('following.toast.checkQueued'));
    },
  });

  const sourceName = (id: string) => {
    const known = sources.data?.items;
    return sourceDisplayName(
      id,
      known?.find((s) => s.id === id),
      t,
      sourceRemoved(id, known),
    );
  };
  const live = new Set(items.map((i) => i.track_id));
  // nothing checked yet: said once over the list, not on every row
  const allPending =
    items.length > 1 && items.every((i) => checkState(i, throttled.has(i.track_id)) === 'pending');

  return (
    <div className="flex flex-col gap-1">
      {allPending ? <p className="text-small text-text-muted">{t('following.state.allPending')}</p> : null}
      <ul className="m-0 grid list-none grid-cols-1 gap-x-6 p-0 lg:grid-cols-[repeat(2,minmax(0,36rem))]">
        {items.map((item) => (
          <FollowRow
            key={item.track_id}
            item={item}
            sourceName={sourceName(item.source_id)}
            throttled={throttled.has(item.track_id)}
            saidForAll={allPending}
            error={errors[item.track_id]}
            hasError={item.track_id in errors}
            onToggleNotify={() =>
              write.mutate({
                trackId: item.track_id,
                // a stale opt-in the household no longer allows is dropped: E62 refuses it with 422 (INV-9)
                body: { notify: !item.notify, download_new: item.download_new && item.download_allowed },
              })
            }
            onCheck={() => check.mutate(item.track_id)}
            onUnfollow={() => unfollow.mutate({ item })}
          />
        ))}
        {removed
          .filter((r) => !live.has(r.item.track_id))
          .map((r) => (
            <RemovedFollowRow
              key={r.item.track_id}
              item={r.item}
              error={errors[r.item.track_id]}
              hasError={r.item.track_id in errors}
              pending={restore.isPending && restore.variables === r.item.track_id}
              onUndo={() => restore.mutate(r.item.track_id)}
            />
          ))}
      </ul>
    </div>
  );
}

/** What the last check of a follow says; a "check now" the server declined outranks the stored state. */
function checkState(item: FollowItem, throttled: boolean) {
  if (throttled) return 'throttled';
  if (item.check_state === 'suspicious' || item.check_state === 'error') return item.check_state;
  return item.check_state === 'ok' && item.last_check_at ? 'checked' : 'pending';
}

/** What following does for this work, in the words the work page uses (FollowPanel). */
function hintKey(item: FollowItem) {
  if (item.download_new && item.download_allowed)
    return item.notify ? 'follows.hint.download' : 'follows.hint.silentDownload';
  return item.notify ? 'follows.hint.on' : 'follows.hint.silent';
}

function RemovedFollowRow({
  item,
  error,
  hasError,
  pending,
  onUndo,
}: {
  item: FollowItem;
  error: unknown;
  hasError: boolean;
  pending: boolean;
  onUndo: () => void;
}) {
  const { t } = useT();
  return (
    <li
      aria-label={t('following.removed.label', { title: item.work_title })}
      className="flex flex-col gap-2 border-b border-border py-3"
    >
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className="shrink-0 opacity-50">
          <Cover coverId={item.cover_id} title={item.work_title} size="sm" />
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span dir="auto" className="os-title line-clamp-2 text-lead font-medium text-text-muted">
            {item.work_title}
          </span>
          <span className="text-small text-text-muted">{t('follows.toast.unfollowed')}</span>
        </span>
        <Button loading={pending} onClick={onUndo}>
          {t('follows.toast.undo')}
        </Button>
      </div>
      {hasError ? <ErrorState error={error} /> : null}
    </li>
  );
}

function FollowRow({
  item,
  sourceName,
  throttled,
  saidForAll,
  error,
  hasError,
  onToggleNotify,
  onCheck,
  onUnfollow,
}: {
  item: FollowItem;
  sourceName: string;
  throttled: boolean;
  /** the list already says that no follow has been checked yet */
  saidForAll: boolean;
  error: unknown;
  hasError: boolean;
  onToggleNotify: () => void;
  onCheck: () => void;
  onUnfollow: () => void;
}) {
  const { t, tn, lang, formatDate } = useT();
  const state = checkState(item, throttled);
  const troubled = state === 'suspicious' || state === 'error';
  let status: string | null = null;
  if (state === 'checked')
    status = t('following.state.checked', { time: formatDate(item.last_check_at ?? '', 'relative') });
  else if (state !== 'pending') status = t(`following.state.${state}`);
  else if (!saidForAll) status = t('following.state.pending');

  let language = item.language;
  try {
    language = new Intl.DisplayNames([lang], { type: 'language' }).of(item.language) ?? item.language;
  } catch {
    // keep the tag
  }

  return (
    <li aria-label={item.work_title} className="flex flex-col gap-2 border-b border-border py-3">
      <div className="flex items-start gap-3">
        {/* with very large text the words go under the cover instead of into a sliver beside it */}
        <Link
          to={`/works/${item.work_id}`}
          className="flex min-w-0 flex-1 flex-wrap items-start gap-3 text-text no-underline"
        >
          <Cover coverId={item.cover_id} title={item.work_title} size="sm" />
          <span className="flex min-w-0 flex-1 basis-36 flex-col gap-1">
            <span dir="auto" className="os-title line-clamp-2 text-lead font-medium">
              {item.work_title}
            </span>
            <span className="flex flex-wrap gap-x-3 text-small text-text-muted">
              <bdi>{sourceName}</bdi>
              <span>{language}</span>
            </span>
            {item.new_units > 0 ? (
              <span className="flex">
                <Badge tone="new" count={item.new_units}>
                  {tn('follows.badge.new', item.new_units)}
                </Badge>
                <span className="sr-only">{tn('follows.badge.new', item.new_units)}</span>
              </span>
            ) : null}
            {status ? (
              <span className={cx('flex items-start gap-1.5 text-small', !troubled && 'text-text-muted')}>
                {troubled ? (
                  <CircleAlert
                    aria-hidden="true"
                    size={16}
                    strokeWidth={1.75}
                    className="mt-1 shrink-0 text-warning"
                  />
                ) : null}
                {status}
              </span>
            ) : null}
            <span className="flex items-start gap-1.5 text-small text-text-muted">
              {item.notify ? null : (
                <BellOff aria-hidden="true" size={16} strokeWidth={1.75} className="mt-1 shrink-0" />
              )}
              {t(hintKey(item))}
            </span>
          </span>
        </Link>
        {/* at the page's edge the tooltip ends with the button, or a long title widens the page */}
        <ItemMenu
          label={t('following.menu.label', { title: item.work_title })}
          tipAtEnd
          actions={[
            {
              key: 'notify',
              label: t(item.notify ? 'following.menu.notifyOff' : 'following.menu.notifyOn'),
              onSelect: onToggleNotify,
            },
            { key: 'check', label: t('following.menu.checkNow'), onSelect: onCheck },
            { key: 'unfollow', label: t('following.menu.unfollow'), onSelect: onUnfollow, danger: true },
          ]}
        />
      </div>
      {hasError ? <ErrorState error={error} /> : null}
    </li>
  );
}
