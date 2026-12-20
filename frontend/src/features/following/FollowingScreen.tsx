import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { api } from '../../api/client';
import { keys } from '../../api/keys';
import type { FollowCheckRequested, FollowItem, FollowList, FollowWrite } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useSources } from '../search/hooks';
import { ItemMenu } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';

/** E60 list of the profile's follows, with notify toggle (E62), check now (E69) and unfollow + undo (E63/E64). */
export default function FollowingScreen() {
  const { t } = useT();
  const navigate = useNavigate();
  const list = useQuery({
    queryKey: keys.follows.list,
    queryFn: ({ signal }) => api.get<FollowList>('/api/follows', { signal }),
  });
  const items = list.data?.items ?? [];

  return (
    <div className="mx-auto flex w-full max-w-220 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <div className="flex items-baseline justify-between gap-3">
        <h1 className="text-title-2 font-semibold">{t('following.title')}</h1>
        <Link to="/updates" className="text-body">
          {t('following.updates.link')}
        </Link>
      </div>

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
      ) : items.length === 0 ? (
        <EmptyState
          title={t('following.empty.title')}
          action={<Button onClick={() => navigate('/search')}>{t('following.empty.action')}</Button>}
        />
      ) : (
        <FollowRows items={items} />
      )}
    </div>
  );
}

function FollowRows({ items }: { items: FollowItem[] }) {
  const { t } = useT();
  const toast = useToast();
  const queryClient = useQueryClient();
  const sources = useSources();
  const [throttled, setThrottled] = useState<ReadonlySet<string>>(new Set());
  const refresh = () => queryClient.invalidateQueries({ queryKey: keys.follows.all });

  const write = useMutation({
    mutationFn: ({ trackId, body }: { trackId: string; body: FollowWrite }) =>
      api.put<FollowItem>(`/api/follows/${trackId}`, body),
    onSuccess: refresh,
  });
  const restore = useMutation({
    mutationFn: (trackId: string) => api.post<FollowItem>(`/api/follows/${trackId}/restore`),
    onSettled: refresh,
  });
  const unfollow = useMutation({
    mutationFn: (trackId: string) => api.del(`/api/follows/${trackId}`) as Promise<unknown>,
    onSuccess: (_data, trackId) => {
      toast.confirm(t('follows.toast.unfollowed'), {
        action: { label: t('follows.toast.undo'), onClick: () => restore.mutate(trackId) },
      });
      return refresh();
    },
  });
  const check = useMutation({
    mutationFn: (trackId: string) => api.post<FollowCheckRequested>(`/api/follows/${trackId}/check`),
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

  const sourceName = (id: string) => sources.data?.items.find((s) => s.id === id)?.name ?? id;

  return (
    <ul className="m-0 flex list-none flex-col p-0">
      {items.map((item) => (
        <FollowRow
          key={item.track_id}
          item={item}
          sourceName={sourceName(item.source_id)}
          throttled={throttled.has(item.track_id)}
          onToggleNotify={() =>
            write.mutate({
              trackId: item.track_id,
              body: { notify: !item.notify, download_new: item.download_new },
            })
          }
          onCheck={() => check.mutate(item.track_id)}
          onUnfollow={() => unfollow.mutate(item.track_id)}
        />
      ))}
    </ul>
  );
}

function FollowRow({
  item,
  sourceName,
  throttled,
  onToggleNotify,
  onCheck,
  onUnfollow,
}: {
  item: FollowItem;
  sourceName: string;
  throttled: boolean;
  onToggleNotify: () => void;
  onCheck: () => void;
  onUnfollow: () => void;
}) {
  const { t, lang, formatDate } = useT();
  let status: string;
  if (throttled) status = t('following.state.throttled');
  else if (item.check_state === 'suspicious') status = t('following.state.suspicious');
  else if (item.check_state === 'error') status = t('following.state.error');
  else if (item.check_state === 'ok' && item.last_check_at)
    status = t('following.state.checked', { time: formatDate(item.last_check_at, 'relative') });
  else status = t('following.state.pending');

  let language = item.language;
  try {
    language = new Intl.DisplayNames([lang], { type: 'language' }).of(item.language) ?? item.language;
  } catch {
    // keep the tag
  }

  return (
    <li aria-label={item.work_title} className="flex items-center gap-3 border-b border-border py-3">
      <Link to={`/works/${item.work_id}`} className="flex min-w-0 flex-1 items-center gap-3 no-underline">
        <Cover coverId={item.cover_id} title={item.work_title} size="sm" />
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="line-clamp-2 font-read text-lead font-medium text-text">
            <bdi>{item.work_title}</bdi>
          </span>
          <span className="text-small text-text-muted">
            {t('following.row.source', { source: sourceName, language })}
          </span>
          <span className="text-small text-text-muted">{status}</span>
          {item.notify ? null : (
            <span className="text-small text-text-muted">{t('following.notify.off')}</span>
          )}
        </span>
      </Link>
      <ItemMenu
        label={t('following.menu.label', { title: item.work_title })}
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
    </li>
  );
}
