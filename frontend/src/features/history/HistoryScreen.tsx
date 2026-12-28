import { type CSSProperties, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import type { HistoryEntry } from '../../api/types';
import { Button } from '../../components/Button';
import { Cover } from '../../components/Cover';
import { Dialog } from '../../components/Dialog';
import { EmptyState } from '../../components/EmptyState';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { type I18n, useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { unitLabel } from '../reader/unitLabel';
import { ItemMenu } from '../shelf/ItemMenu';
import { Pending } from '../shelf/Pending';
import { ShelfHeader } from '../shelf/ShelfHeader';
import { useHistoryActions, useHistoryList, useHistorySettings, useStats } from './hooks';

/** The short form of a list row: "1 h 20 min". */
function duration(seconds: number, i18n: I18n): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return i18n.t('history.duration.lt1');
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  const vars = { h: i18n.formatNumber(h), m: i18n.formatNumber(m) };
  if (h === 0) return i18n.t('history.duration.m', vars);
  return m === 0 ? i18n.t('history.duration.h', vars) : i18n.t('history.duration.hm', vars);
}

/** The total in words, where a day is 24 hours spent reading (owner decision), not a calendar day. */
function readingTime(minutes: number, { t, tn }: I18n): string {
  if (minutes < 1) return t('history.time.lt1');
  const d = Math.floor(minutes / 1440);
  const h = Math.floor((minutes % 1440) / 60);
  const m = minutes % 60;
  return [
    d > 0 ? tn('history.day', d) : '',
    h > 0 ? tn('history.hour', h) : '',
    m > 0 ? tn('history.minute', m) : '',
  ]
    .filter(Boolean)
    .map((part) => part.replace(' ', '\u00a0')) // a number never parts from its unit at a line end
    .join(t('history.time.join'));
}

/** Local calendar day of an instant, as a sortable key (the browser's zone, the same one sent as `tz`). */
const dayKey = (at: string | Date): string => {
  const d = new Date(at);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

/** One work on one day: all its sessions of that day, newest first. */
interface DayWork {
  work: HistoryEntry['work'];
  entries: HistoryEntry[];
}

interface Day {
  key: string;
  iso: string;
  works: DayWork[];
}

/** The entries come newest first, so a day is one run of them; a work read twice that day is still one row. */
function groupByDay(entries: HistoryEntry[]): Day[] {
  const days: Day[] = [];
  for (const entry of entries) {
    const key = dayKey(entry.started_at);
    let day = days[days.length - 1];
    if (day?.key !== key) {
      day = { key, iso: entry.started_at, works: [] };
      days.push(day);
    }
    const row = day.works.find((w) => w.work.id === entry.work.id);
    if (row) row.entries.push(entry);
    else day.works.push({ work: entry.work, entries: [entry] });
  }
  return days;
}

function TimeRead() {
  const i18n = useT();
  const { t, tn } = i18n;
  const stats = useStats('all', Intl.DateTimeFormat().resolvedOptions().timeZone);
  const minutes = Math.round((stats.data?.active_seconds ?? 0) / 60);
  return (
    <section
      aria-labelledby="history-time"
      className="flex flex-col gap-1 lg:sticky lg:top-[calc(var(--header-h)+1.5rem)] lg:self-start"
    >
      <h2 id="history-time" className="text-body font-medium text-text-muted">
        {t('history.time.title')}
      </h2>
      {stats.isError ? (
        <ErrorState error={stats.error} onRetry={() => stats.refetch()} />
      ) : !stats.data ? (
        <Pending>
          <Skeleton className="h-16 w-full max-w-prose" />
        </Pending>
      ) : (
        <>
          <p className="m-0 max-w-[14ch] text-balance text-display font-semibold tabular-nums max-[22.4375rem]:text-title-1">
            {readingTime(minutes, i18n)}
          </p>
          {/* only a figure with days in it needs saying what a day is */}
          {minutes >= 1440 ? (
            <p className="m-0 text-small tabular-nums text-text-muted">
              {t('history.time.total', { minutes: tn('history.minute', minutes) })}
            </p>
          ) : null}
        </>
      )}
    </section>
  );
}

function DayLabel({ iso }: { iso: string }) {
  const { t, lang } = useT();
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const key = dayKey(iso);
  if (key === dayKey(now)) return <>{t('history.day.today')}</>;
  if (key === dayKey(yesterday)) return <>{t('history.day.yesterday')}</>;
  const date = new Date(iso);
  const format = new Intl.DateTimeFormat(lang === 'ar' ? 'ar-u-nu-latn' : 'en', {
    weekday: 'long',
    day: 'numeric',
    month: 'short',
    ...(date.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }),
  });
  return <>{format.format(date)}</>;
}

function Row({
  row,
  index,
  onRemoveDay,
  onRemoveWork,
}: {
  row: DayWork;
  index: number;
  onRemoveDay: () => void;
  onRemoveWork: () => void;
}) {
  const i18n = useT();
  const { t, tn } = i18n;
  const { work, entries } = row;
  const latest = entries[0]?.unit;
  const chapters = new Set(entries.map((e) => e.unit.id)).size;
  const seconds = entries.reduce((sum, e) => sum + e.active_seconds, 0);
  const label = latest
    ? unitLabel(chapters > 1 && latest.number ? { ...latest, title: null } : latest, t)
    : '';
  const count = tn('history.chapters', chapters);
  const what =
    chapters > 1
      ? label
        ? t('history.row.last', { count, label })
        : count
      : label === work.title
        ? ''
        : label;
  return (
    <li
      className="relative flex min-w-0 items-center gap-1 has-aria-expanded:z-(--layer-overlay)"
      style={{ '--i': index } as CSSProperties}
    >
      <Link
        to={`/works/${work.id}`}
        viewTransition
        className="flex min-h-11 min-w-0 flex-1 items-center gap-3 text-text no-underline"
      >
        <Cover coverId={work.cover_id} title={work.title} size="sm" className="os-lift os-press" />
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span dir="auto" className="os-title line-clamp-2 text-body font-medium">
            {work.title}
          </span>
          {what ? <span className="line-clamp-2 text-small text-text-muted">{what}</span> : null}
        </span>
        {/* the times stand in one column at the end, to run the eye down */}
        {seconds > 0 ? (
          <span className="shrink-0 text-small tabular-nums text-text-muted">{duration(seconds, i18n)}</span>
        ) : null}
      </Link>
      <span className="-me-2">
        <ItemMenu
          label={t('history.row.menu', { title: work.title })}
          tipAtEnd
          actions={[
            { key: 'day', label: t('history.row.removeDay'), onSelect: onRemoveDay },
            { key: 'work', label: t('history.row.removeWork'), onSelect: onRemoveWork },
          ]}
        />
      </span>
    </li>
  );
}

export default function HistoryScreen() {
  const { t } = useT();
  const navigate = useNavigate();
  const [confirming, setConfirming] = useState(false);
  const [removing, setRemoving] = useState<{ id: string; title: string } | null>(null);
  const list = useHistoryList();
  const settings = useHistorySettings();
  const actions = useHistoryActions();
  const days = useMemo(() => groupByDay((list.data?.pages ?? []).flatMap((p) => p.items)), [list.data]);
  const paused = settings.data?.enabled === false;
  // with nothing listed there is no time to show either
  const nothing = list.data !== undefined && days.length === 0 && !list.isError;

  return (
    <div className="mx-auto flex w-full max-w-(--page-max) flex-col overflow-x-clip gap-3 px-4 py-4 md:px-5 lg:px-8 lg:py-7">
      <ShelfHeader
        actions={
          <ItemMenu
            label={t('history.menu')}
            tipAtEnd
            actions={[
              ...(settings.data
                ? [
                    {
                      key: 'pause',
                      label: t(paused ? 'history.pause.resume' : 'history.pause.action'),
                      onSelect: () => actions.setEnabled.mutate(paused),
                    },
                  ]
                : []),
              {
                key: 'clear',
                label: t('history.clear.action'),
                danger: true,
                onSelect: () => {
                  actions.clearAll.reset();
                  setConfirming(true);
                },
              },
            ]}
          />
        }
      />

      {actions.setEnabled.isError ? <ErrorState error={actions.setEnabled.error} /> : null}
      {paused ? (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
          <p className="m-0 text-body">{t('history.pause.on')}</p>
          <Button loading={actions.setEnabled.isPending} onClick={() => actions.setEnabled.mutate(true)}>
            {t('history.pause.resume')}
          </Button>
        </div>
      ) : null}

      {/* on a desktop the figure stays beside the list as it scrolls */}
      <div
        className={cx(
          'mt-2 flex flex-col gap-8',
          !nothing && 'lg:grid lg:grid-cols-[18rem_minmax(0,1fr)] lg:gap-12',
        )}
      >
        {nothing ? null : <TimeRead />}
        {/* two rows side by side where there is room, so a time and its menu stay near their title */}
        <div className="flex min-w-0 max-w-[36rem] flex-col gap-6 xl:max-w-[80rem]">
          {actions.removeEntries.isError ? <ErrorState error={actions.removeEntries.error} /> : null}
          {list.isError && days.length === 0 ? (
            <ErrorState error={list.error} onRetry={() => list.refetch()} />
          ) : !list.data ? (
            <Pending>
              <Skeleton className="h-40 w-full" />
            </Pending>
          ) : days.length === 0 ? (
            // while paused the line above says why, and opening a chapter would add nothing here
            paused ? null : (
              <EmptyState
                title={t('history.list.empty')}
                action={<Button onClick={() => navigate('/shelf')}>{t('history.list.empty.action')}</Button>}
              />
            )
          ) : (
            <>
              {days.map((day) => (
                <section key={day.key} aria-labelledby={`day-${day.key}`} className="flex flex-col gap-3">
                  <h2
                    id={`day-${day.key}`}
                    className="border-b border-border pb-2 text-title-3 font-semibold"
                  >
                    <DayLabel iso={day.iso} />
                  </h2>
                  <ul className="os-stagger m-0 grid list-none gap-x-12 gap-y-4 p-0 xl:grid-cols-2">
                    {day.works.map((row, i) => (
                      <Row
                        key={row.work.id}
                        row={row}
                        index={i}
                        onRemoveDay={() => actions.removeEntries.mutate(row.entries.map((e) => e.id))}
                        onRemoveWork={() => {
                          actions.removeWork.reset();
                          setRemoving({ id: row.work.id, title: row.work.title });
                        }}
                      />
                    ))}
                  </ul>
                </section>
              ))}
              {list.isError ? <ErrorState error={list.error} onRetry={() => list.fetchNextPage()} /> : null}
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
        </div>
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
