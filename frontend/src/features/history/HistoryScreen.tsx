import { type ReactNode, useMemo, useState } from 'react';
import { Link } from 'react-router';
import type { HistoryEntry, StatsRange } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { Dialog } from '../../components/Dialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Segmented } from '../../components/Segmented';
import { Skeleton } from '../../components/Skeleton';
import { type I18n, useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';
import { unitLabel } from '../reader/unitLabel';
import { Switch } from '../settings/Switch';
import { ItemMenu } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { useHistoryActions, useHistoryList, useHistorySettings, useStats } from './hooks';

const RANGES: StatsRange[] = ['7d', '30d', '365d', 'all'];

function duration(seconds: number, i18n: I18n): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return i18n.t('history.duration.lt1');
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  const vars = { h: i18n.formatNumber(h), m: i18n.formatNumber(m) };
  if (h === 0) return i18n.t('history.duration.m', vars);
  return m === 0 ? i18n.t('history.duration.h', vars) : i18n.t('history.duration.hm', vars);
}

/** Local calendar day of an instant, as a sortable key (the browser's zone, the same one sent as `tz`). */
const dayKey = (iso: string): string => {
  const d = new Date(iso);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

function Figure({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 border-b border-border py-3">
      <dt className="text-small text-text-muted">{label}</dt>
      <dd className="text-lead font-medium tabular-nums">{children}</dd>
    </div>
  );
}

function StatsBlock({ range, tz }: { range: StatsRange; tz: string }) {
  const i18n = useT();
  const { t, tn } = i18n;
  const stats = useStats(range, tz);
  if (stats.isError) return <ErrorState error={stats.error} onRetry={() => stats.refetch()} />;
  if (!stats.data) {
    return (
      <Pending>
        <Skeleton className="h-56 w-full" />
      </Pending>
    );
  }
  const s = stats.data;
  return (
    <dl className="m-0 flex flex-col">
      <Figure label={t('history.stat.time')}>{duration(s.active_seconds, i18n)}</Figure>
      <Figure label={t('history.stat.days')}>{tn('history.days', s.days_read)}</Figure>
      <Figure label={t('history.stat.streak')}>{tn('history.days', s.current_streak_days)}</Figure>
      <Figure label={t('history.stat.longest')}>{tn('history.days', s.longest_streak_days)}</Figure>
      <Figure label={t('history.stat.finished')}>{tn('history.chapters', s.units_completed)}</Figure>
      <div className="flex flex-col gap-1 border-b border-border py-3">
        <dt className="text-small text-text-muted">{t('history.stat.top')}</dt>
        <dd className="m-0">
          {s.top_works.length === 0 ? (
            <span className="text-body text-text-muted">{t('history.stat.topNone')}</span>
          ) : (
            <ol className="m-0 flex list-none flex-col gap-1 p-0">
              {s.top_works.map((w) => (
                <li key={w.work.id} className="font-read text-body tabular-nums">
                  <Link
                    to={`/works/${w.work.id}`}
                    className="inline-flex min-h-11 items-center text-text lg:min-h-0"
                  >
                    {t('history.topWork', { title: w.work.title, time: duration(w.active_seconds, i18n) })}
                  </Link>
                </li>
              ))}
            </ol>
          )}
        </dd>
      </div>
    </dl>
  );
}

function Row({
  entry,
  onRemoveOne,
  onRemoveWork,
}: {
  entry: HistoryEntry;
  onRemoveOne: () => void;
  onRemoveWork: () => void;
}) {
  const i18n = useT();
  const { t, lang } = i18n;
  const time = useMemo(
    () => new Intl.DateTimeFormat(lang === 'ar' ? 'ar-u-nu-latn' : 'en', { timeStyle: 'short' }),
    [lang],
  );
  const label = unitLabel(entry.unit, t);
  return (
    <li className="flex items-center gap-3 border-b border-border py-3">
      <Link to={`/works/${entry.work.id}`} className="shrink-0" tabIndex={-1} aria-hidden="true">
        <Cover coverId={entry.work.cover_id} title={entry.work.title} size="sm" />
      </Link>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <Link
          to={`/works/${entry.work.id}`}
          className="line-clamp-2 font-read text-lead font-medium text-text no-underline"
        >
          <bdi>{entry.work.title}</bdi>
        </Link>
        {label ? <span className="text-small text-text-muted">{label}</span> : null}
        <span className="text-caption tabular-nums text-text-muted">
          {t('history.row.range', {
            from: time.format(new Date(entry.started_at)),
            to: time.format(new Date(entry.ended_at)),
          })}{' '}
          · {duration(entry.active_seconds, i18n)}
          {entry.completed ? (
            <>
              {' · '}
              <span>{t('history.row.finished')}</span>
            </>
          ) : null}
        </span>
      </div>
      <ItemMenu
        label={t('history.row.menu', { title: entry.work.title })}
        actions={[
          { key: 'one', label: t('history.row.removeOne'), onSelect: onRemoveOne },
          { key: 'work', label: t('history.row.removeWork'), onSelect: onRemoveWork },
        ]}
      />
    </li>
  );
}

export default function HistoryScreen() {
  const i18n = useT();
  const { t, lang } = i18n;
  const [range, setRange] = useState<StatsRange>('30d');
  const [confirming, setConfirming] = useState(false);
  const [removing, setRemoving] = useState<{ id: string; title: string } | null>(null);
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const list = useHistoryList();
  const settings = useHistorySettings();
  const actions = useHistoryActions();
  const dayFormat = useMemo(
    () =>
      new Intl.DateTimeFormat(lang === 'ar' ? 'ar-u-nu-latn' : 'en', {
        weekday: 'long',
        day: 'numeric',
        month: 'long',
        year: 'numeric',
      }),
    [lang],
  );

  const groups = useMemo(() => {
    const out: { key: string; label: string; items: HistoryEntry[] }[] = [];
    for (const page of list.data?.pages ?? []) {
      for (const entry of page.items) {
        const key = dayKey(entry.started_at);
        const last = out[out.length - 1];
        if (last && last.key === key) last.items.push(entry);
        else out.push({ key, label: dayFormat.format(new Date(entry.started_at)), items: [entry] });
      }
    }
    return out;
  }, [list.data, dayFormat]);

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col gap-5 px-4 py-6 md:px-5 lg:px-8 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('history.title')}</h1>
      <ShelfSectionNav />

      <div className="flex w-full flex-col gap-5 lg:grid lg:grid-cols-[22rem_minmax(0,1fr)] lg:items-start lg:gap-10">
        <section aria-labelledby="history-stats" className="flex flex-col gap-3 lg:sticky lg:top-6">
          <h2 id="history-stats" className="text-title-3 font-semibold">
            {t('history.stats.title')}
          </h2>
          <Segmented
            label={t('history.range.label')}
            value={range}
            onChange={setRange}
            options={RANGES.map((r) => ({ value: r, label: t(`history.range.${r}`) }))}
          />
          <StatsBlock range={range} tz={tz} />
        </section>

        <section aria-labelledby="history-list" className="flex flex-col gap-3">
          <h2 id="history-list" className="text-title-3 font-semibold">
            {t('history.list.title')}
          </h2>
          <Switch
            label={t('history.pause.label')}
            description={t('history.pause.hint')}
            checked={settings.data ? !settings.data.enabled : false}
            disabled={!settings.data || actions.setEnabled.isPending}
            onChange={(paused) => actions.setEnabled.mutate(!paused)}
          />
          {actions.setEnabled.isError ? <ErrorState error={actions.setEnabled.error} /> : null}
          {list.isError ? (
            <ErrorState error={list.error} onRetry={() => list.refetch()} />
          ) : !list.data ? (
            <Pending>
              <Skeleton className="h-40 w-full" />
            </Pending>
          ) : groups.length === 0 ? (
            <EmptyState title={t('history.list.empty')} />
          ) : (
            <>
              {groups.map((group) => (
                <div key={group.key} className="flex flex-col">
                  <h3 className="pt-3 text-small font-medium text-text-muted">{group.label}</h3>
                  <ul className="m-0 flex list-none flex-col p-0">
                    {group.items.map((entry) => (
                      <Row
                        key={entry.id}
                        entry={entry}
                        onRemoveOne={() => actions.removeEntry.mutate(entry.id)}
                        onRemoveWork={() => {
                          actions.removeWork.reset();
                          setRemoving({ id: entry.work.id, title: entry.work.title });
                        }}
                      />
                    ))}
                  </ul>
                </div>
              ))}
              {list.hasNextPage ? (
                <Button
                  variant="secondary"
                  className="self-start"
                  loading={list.isFetchingNextPage}
                  onClick={() => list.fetchNextPage()}
                >
                  {t('history.list.more')}
                </Button>
              ) : null}
            </>
          )}
          {actions.removeEntry.isError ? <ErrorState error={actions.removeEntry.error} /> : null}
          <Button
            variant="danger"
            className="self-start"
            onClick={() => {
              actions.clearAll.reset();
              setConfirming(true);
            }}
          >
            {t('history.clear.action')}
          </Button>
        </section>
      </div>

      <Dialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        title={t('history.removeWork.title')}
        description={t('history.removeWork.body', { title: removing?.title ?? '' })}
      >
        {actions.removeWork.isError ? <ErrorState error={actions.removeWork.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={() => setRemoving(null)}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={actions.removeWork.isPending}
            onClick={() => {
              if (removing) actions.removeWork.mutate(removing.id, { onSuccess: () => setRemoving(null) });
            }}
          >
            {t('history.removeWork.action')}
          </Button>
        </div>
      </Dialog>

      <Dialog
        open={confirming}
        onClose={() => setConfirming(false)}
        title={t('history.clear.title')}
        description={t('history.clear.body')}
      >
        {actions.clearAll.isError ? <ErrorState error={actions.clearAll.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="quiet" onClick={() => setConfirming(false)}>
            {t('common.cancel')}
          </Button>
          <Button
            variant="danger"
            loading={actions.clearAll.isPending}
            onClick={() => actions.clearAll.mutate(undefined, { onSuccess: () => setConfirming(false) })}
          >
            {t('history.clear.action')}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
