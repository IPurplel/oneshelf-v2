import { Check } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import type { TrackFollow } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { unitLabel } from '../reader/unitLabel';
import { useSources } from '../search/hooks';
import { useUnits } from '../work/hooks';
import { useFollowActions, useMarkWorkNotificationsRead, useWorkFollows } from './hooks';
import { useNewUnits } from './useFollowSummary';

/** Follow buttons per followable track and the list of new chapters (phase 4, P4-10). Nothing renders without a followable track (O-22). */
export function FollowPanel({ workId }: { workId: string }) {
  const { t, tn } = useT();
  const follows = useWorkFollows(workId);
  const sources = useSources();
  const unread = useNewUnits(workId);
  const markRead = useMarkWorkNotificationsRead(workId);
  const marked = useRef(false);

  // O-26: the work page itself marks the work's notifications read, once per visit.
  useEffect(() => {
    if (unread > 0 && !marked.current) {
      marked.current = true;
      markRead.mutate();
    }
  }, [unread, markRead]);

  const tracks = (follows.data?.tracks ?? []).filter((x) => x.followable);
  if (tracks.length === 0) return null;
  const newTotal = tracks.reduce((n, x) => n + x.new_unit_ids.length, 0);
  const sourceName = (id: string) => sources.data?.items.find((s) => s.id === id)?.name ?? id;

  return (
    <section aria-labelledby={`follow-${workId}`} className="flex flex-col gap-3">
      <h2 id={`follow-${workId}`} className="sr-only">
        {t('follows.panel.title')}
      </h2>
      {newTotal > 0 ? <p className="text-body font-medium">{tn('follows.badge.new', newTotal)}</p> : null}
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
      {track.new_unit_ids.length > 0 ? <NewUnits track={track} /> : null}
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
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    root.current?.querySelector<HTMLElement>('[role^="menuitem"]')?.focus();
    const onDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  if (!following) {
    return (
      <div className="flex flex-col items-end gap-1">
        <Button
          variant="secondary"
          aria-label={`${t('follows.action.follow')} · ${label}`}
          loading={actions.write.isPending}
          onClick={() =>
            actions.write.mutate(
              { notify: true, download_new: false },
              { onSuccess: () => toast.confirm(t('follows.toast.followed')) },
            )
          }
        >
          {t('follows.action.follow')}
        </Button>
        {actions.write.isError ? <ErrorState error={actions.write.error} /> : null}
      </div>
    );
  }

  const rowClass = (danger?: boolean) =>
    cx(
      'flex min-h-11 w-full items-center justify-between gap-3 rounded-control px-3 text-start text-body hover:bg-surface-sunk',
      danger ? 'text-danger' : 'text-text',
    );
  const check = (text: string, checked: boolean, onSelect: () => void) => (
    <button
      type="button"
      role="menuitemcheckbox"
      aria-checked={checked}
      onClick={onSelect}
      className={rowClass()}
    >
      {text}
      {checked ? <Check aria-hidden="true" size={20} strokeWidth={1.75} /> : null}
    </button>
  );

  return (
    <div ref={root} className="relative">
      <Button
        ref={trigger}
        variant="secondary"
        aria-label={`${t('follows.action.following')} · ${label}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {t('follows.action.following')}
      </Button>
      {open ? (
        <div
          role="menu"
          aria-label={t('follows.menu.label')}
          className="absolute end-0 top-full z-(--layer-overlay) mt-1 w-64 rounded-control border border-border bg-surface p-1 shadow-overlay"
        >
          {check(t('follows.menu.notify'), following.notify, () =>
            actions.write.mutate({ notify: !following.notify, download_new: following.download_new }),
          )}
          {following.download_allowed
            ? check(t('follows.menu.download'), following.download_new, () =>
                actions.write.mutate({ notify: following.notify, download_new: !following.download_new }),
              )
            : null}
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              actions.remove.mutate(undefined, {
                onSuccess: () =>
                  toast.confirm(t('follows.toast.unfollowed'), {
                    action: { label: t('follows.toast.undo'), onClick: () => actions.restore.mutate() },
                  }),
              });
            }}
            className={rowClass(true)}
          >
            {t('follows.menu.unfollow')}
          </button>
        </div>
      ) : null}
    </div>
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
