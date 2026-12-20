import { useEffect, useRef } from 'react';
import { Link } from 'react-router';
import type { TrackFollow } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Menu, type MenuItem } from '../../components/Menu';
import { useT } from '../../i18n';
import { unitLabel } from '../reader/unitLabel';
import { useSources } from '../search/hooks';
import { useUnits } from '../work/hooks';
import { useFollowActions, useMarkWorkNotificationsRead, useWorkFollows } from './hooks';
import { useNewUnits } from './useFollowSummary';

/** Follow buttons per followable track and the list of new chapters (phase 4, P4-10). Nothing renders without a followable track (O-22). */
export function FollowPanel({ workId }: { workId: string }) {
  const { t } = useT();
  const follows = useWorkFollows(workId);
  const sources = useSources();
  const unread = useNewUnits(workId);
  const markRead = useMarkWorkNotificationsRead(workId);
  // the work last marked: a work-to-work navigation can keep this component mounted (frontend review LATER 3)
  const marked = useRef<string | null>(null);

  // O-26: the work page itself marks the work's notifications read, once per visit.
  useEffect(() => {
    if (unread > 0 && marked.current !== workId) {
      marked.current = workId;
      markRead.mutate();
    }
  }, [unread, markRead, workId]);

  const tracks = (follows.data?.tracks ?? []).filter((x) => x.followable);
  if (tracks.length === 0) return null;
  const sourceName = (id: string) => sources.data?.items.find((s) => s.id === id)?.name ?? id;

  return (
    <section aria-labelledby={`follow-${workId}`} className="flex flex-col gap-3">
      <h2 id={`follow-${workId}`} className="sr-only">
        {t('follows.panel.title')}
      </h2>
      <ul className="flex flex-col gap-3">
        {tracks.map((x) => (
          <TrackRow key={x.track_id} track={x} sourceName={sourceName(x.source_id)} />
        ))}
      </ul>
    </section>
  );
}

function TrackRow({ track, sourceName }: { track: TrackFollow; sourceName: string }) {
  const { t, lang } = useT();
  const language = (() => {
    try {
      return new Intl.DisplayNames([lang], { type: 'language' }).of(track.language) ?? track.language;
    } catch {
      return track.language;
    }
  })();
  return (
    <li className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-small text-text-muted">
          <bdi>{sourceName}</bdi> · {language}
        </p>
        <FollowControl track={track} label={`${sourceName} · ${language}`} t={t} />
      </div>
    </li>
  );
}

function FollowControl({
  track,
  label,
  t,
}: {
  track: TrackFollow;
  label: string;
  t: ReturnType<typeof useT>['t'];
}) {
  const toast = useToast();
  const actions = useFollowActions(track.track_id);
  const following = track.following;
  // S-18: a failed write, unfollow or Undo is said inline under the control, never only silently.
  const failed = actions.write.error ?? actions.remove.error ?? actions.restore.error;
  const clearErrors = () => {
    actions.write.reset();
    actions.remove.reset();
    actions.restore.reset();
  };
  const toggle = (patch: { notify?: boolean; download_new?: boolean }) => {
    if (!following) return;
    clearErrors();
    // a stale opt-in the household no longer allows is dropped: E62 refuses it with 422 (INV-9)
    const downloadNew = following.download_new && following.download_allowed;
    actions.write.mutate({ notify: following.notify, download_new: downloadNew, ...patch });
  };

  const error = failed ? <ErrorState error={failed} /> : null;

  if (!following) {
    return (
      <div className="flex flex-col items-end gap-1">
        <Button
          variant="secondary"
          aria-label={`${t('follows.action.follow')} · ${label}`}
          loading={actions.write.isPending || actions.restore.isPending}
          onClick={() => {
            clearErrors();
            actions.write.mutate(
              { notify: true, download_new: false },
              { onSuccess: () => toast.confirm(t('follows.toast.followed')) },
            );
          }}
        >
          {t('follows.action.follow')}
        </Button>
        {error}
      </div>
    );
  }

  const items: MenuItem[] = [
    {
      key: 'notify',
      label: t('follows.menu.notify'),
      checked: following.notify,
      onSelect: () => toggle({ notify: !following.notify }),
    },
    ...(following.download_allowed
      ? [
          {
            key: 'download',
            label: t('follows.menu.download'),
            checked: following.download_new,
            onSelect: () => toggle({ download_new: !following.download_new }),
          },
        ]
      : []),
    {
      key: 'unfollow',
      label: t('follows.menu.unfollow'),
      danger: true,
      onSelect: () => {
        clearErrors();
        actions.remove.mutate(undefined, {
          onSuccess: () =>
            toast.confirm(t('follows.toast.unfollowed'), {
              action: { label: t('follows.toast.undo'), onClick: () => actions.restore.mutate() },
            }),
        });
      },
    },
  ];

  return (
    <div className="flex flex-col items-end gap-1">
      <Menu
        label={t('follows.menu.label')}
        items={items}
        widthClass="w-64"
        trigger={(props) => (
          <Button variant="secondary" aria-label={`${t('follows.action.following')} · ${label}`} {...props}>
            {t('follows.action.following')}
          </Button>
        )}
      />
      {error}
    </div>
  );
}

/**
 * The new-chapter links (DESIGN §7: above the chapter list, so on desktop in the main column, not the sticky
 * aside). Renders nothing without new chapters.
 */
export function NewChapters({ workId }: { workId: string }) {
  const { tn } = useT();
  const follows = useWorkFollows(workId);
  const tracks = (follows.data?.tracks ?? []).filter((x) => x.followable && x.new_unit_ids.length > 0);
  if (tracks.length === 0) return null;
  const total = tracks.reduce((n, x) => n + x.new_unit_ids.length, 0);
  return (
    <section aria-labelledby={`new-${workId}`} className="flex flex-col gap-2">
      <h2 id={`new-${workId}`} className="text-body font-medium">
        {tn('follows.badge.new', total)}
      </h2>
      {tracks.map((x) => (
        <NewUnits key={x.track_id} track={x} />
      ))}
    </section>
  );
}

function NewUnits({ track }: { track: TrackFollow }) {
  const { t } = useT();
  const units = useUnits(track.track_id);
  const byId = new Map((units.data?.units ?? []).map((u) => [u.id, u]));
  return (
    <ul className="flex flex-wrap gap-2">
      {track.new_unit_ids.map((id) => {
        const unit = byId.get(id);
        return (
          <li key={id}>
            <Link
              to={`/read/${id}`}
              className="inline-flex min-h-11 items-center rounded-control border border-border-strong px-3 text-small"
            >
              {(unit && unitLabel(unit, t)) || t('follows.new.unit')}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
