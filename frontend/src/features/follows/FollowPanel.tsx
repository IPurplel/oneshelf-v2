import { Bell, BellOff, BellRing } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import type { TrackFollow } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Menu, type MenuItem, type MenuTriggerProps } from '../../components/Menu';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { unitLabel } from '../reader/unitLabel';
import { useSources } from '../search/hooks';
import { useUnits } from '../work/hooks';
import { StageAction } from '../work/StageAction';
import { useFollowActions, useMarkWorkNotificationsRead, useWorkFollows } from './hooks';
import { useNewUnits } from './useFollowSummary';

/**
 * The follow action among the work page's actions (phase 4, P4-10). One followable track is followed with one press;
 * with several, the press opens a sheet with one row each. Nothing renders without a followable track (O-22).
 */
export function FollowPanel({ workId }: { workId: string }) {
  const { t } = useT();
  const follows = useWorkFollows(workId);
  const sources = useSources();
  const unread = useNewUnits(workId);
  const markRead = useMarkWorkNotificationsRead(workId);
  const [open, setOpen] = useState(false);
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
  const first = tracks[0];
  if (!first) return null;
  const sourceName = (id: string) => sources.data?.items.find((s) => s.id === id)?.name ?? id;

  if (tracks.length === 1)
    return <FollowControl track={first} sourceName={sourceName(first.source_id)} variant="action" />;

  const on = tracks.flatMap((x) => (x.following ? [x.following] : []));
  const following = on.length > 0;
  const silent = following && on.every((f) => !f.notify);
  return (
    <>
      <StageAction
        icon={silent ? BellOff : following ? BellRing : Bell}
        fillable={!silent}
        aria-pressed={following}
        onClick={() => setOpen(true)}
      >
        {t(actionKey(following, silent))}
      </StageAction>
      <Sheet open={open} onClose={() => setOpen(false)} title={t('follows.panel.title')}>
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {tracks.map((x) => (
            <li key={x.track_id}>
              <FollowControl
                track={x}
                sourceName={sourceName(x.source_id)}
                variant="row"
                // the message with "Undo" would stand under the sheet, out of reach
                onUnfollowed={() => setOpen(false)}
              />
            </li>
          ))}
        </ul>
      </Sheet>
    </>
  );
}

/** The word on the button. Following without notifications is said on it: it looks the same otherwise. */
const actionKey = (following: boolean, silent: boolean) =>
  !following ? 'follows.action.follow' : silent ? 'follows.action.silent' : 'follows.action.following';

/** What following this work does now, in one line: in the menu that changes it, and in the sheet's rows. */
const hintKey = (f: NonNullable<TrackFollow['following']>) => {
  if (f.download_new && f.download_allowed)
    return f.notify ? 'follows.hint.download' : 'follows.hint.silentDownload';
  return f.notify ? 'follows.hint.on' : 'follows.hint.silent';
};

function FollowControl({
  track,
  sourceName,
  variant,
  onUnfollowed,
}: {
  track: TrackFollow;
  sourceName: string;
  variant: 'action' | 'row';
  onUnfollowed?: () => void;
}) {
  const { t, lang } = useT();
  const toast = useToast();
  const actions = useFollowActions(track.track_id);
  const following = track.following;
  const language = (() => {
    try {
      return new Intl.DisplayNames([lang], { type: 'language' }).of(track.language) ?? track.language;
    } catch {
      return track.language;
    }
  })();
  const label = lang === 'ar' ? `${sourceName}، ${language}` : `${sourceName}, ${language}`;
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
  const follow = () => {
    clearErrors();
    actions.write.mutate(
      { notify: true, download_new: false },
      { onSuccess: () => toast.confirm(t('follows.toast.followed')) },
    );
  };

  const items: MenuItem[] = following
    ? [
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
              onSuccess: () => {
                onUnfollowed?.();
                toast.confirm(t('follows.toast.unfollowed'), {
                  action: { label: t('follows.toast.undo'), onClick: () => actions.restore.mutate() },
                });
              },
            });
          },
        },
      ]
    : [];

  const silent = following !== null && following !== undefined && !following.notify;
  const action = actionKey(Boolean(following), silent);
  const hint = following ? t(hintKey(following)) : undefined;
  const name = `${t(action)} · ${label}`;
  const loading = !following && (actions.write.isPending || actions.restore.isPending);
  const button = (props: Partial<MenuTriggerProps>) =>
    variant === 'action' ? (
      <StageAction
        icon={silent ? BellOff : following ? BellRing : Bell}
        fillable={!silent}
        aria-pressed={following ? true : undefined}
        aria-label={name}
        aria-busy={loading || undefined}
        disabled={loading}
        onClick={following ? undefined : follow}
        {...props}
      >
        {t(action)}
      </StageAction>
    ) : (
      <Button aria-label={name} loading={loading} onClick={following ? undefined : follow} {...props}>
        {t(action)}
      </Button>
    );
  const control = following ? (
    <Menu
      label={t('follows.menu.label')}
      {...(variant === 'action' && hint ? { note: hint } : {})}
      items={items}
      widthClass="w-64"
      trigger={button}
    />
  ) : (
    button({})
  );
  const error = failed ? <ErrorState error={failed} /> : null;

  if (variant === 'row')
    return (
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <p className="flex min-w-0 flex-col">
            <bdi className="text-body">{sourceName}</bdi>
            <span className="text-small text-text-muted">{language}</span>
            {hint ? <span className="text-small text-text-muted">{hint}</span> : null}
          </p>
          {control}
        </div>
        {error}
      </div>
    );
  return (
    <>
      {control}
      {error ? <div className="order-last col-span-full basis-full">{error}</div> : null}
    </>
  );
}

/** The new-chapter links, above the chapter list. Renders nothing without new chapters. */
export function NewChapters({ workId }: { workId: string }) {
  const { tn } = useT();
  const follows = useWorkFollows(workId);
  const tracks = (follows.data?.tracks ?? []).filter((x) => x.followable && x.new_unit_ids.length > 0);
  if (tracks.length === 0) return null;
  const total = tracks.reduce((n, x) => n + x.new_unit_ids.length, 0);
  return (
    <section aria-labelledby={`new-${workId}`} className="flex flex-col gap-2">
      <h2 id={`new-${workId}`} className="text-title-3 font-semibold">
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
    <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
      {track.new_unit_ids.map((id) => {
        const unit = byId.get(id);
        return (
          <li key={id}>
            <Link
              to={`/read/${id}`}
              className="os-press inline-flex min-h-11 items-center rounded-control bg-fill px-3 text-small font-medium no-underline hover:bg-fill-strong"
            >
              {(unit && unitLabel(unit, t)) || t('follows.new.unit')}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
