import {
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  ExternalLink,
  HardDrive,
  Pause,
  Unplug,
} from 'lucide-react';
import { type RefObject, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import type { Unit, WorkProgress } from '../../api/types';
import { Button } from '../../components/Button';
import { IconButton } from '../../components/IconButton';
import { ProgressLine } from '../../components/ProgressLine';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useMediaQuery, WIDE } from '../../lib/useMediaQuery';
import { jobFraction } from '../downloads/hooks';
import { ItemMenu } from '../shelf/ItemMenu';
import { isDownloadable, type WorkDownloads } from './downloads';
import type { UploadRow } from './uploads';

const ROW = 56; // px, = h-14: fixed so the list can be windowed
const WINDOW_AFTER = 200;

/** Rows to mount for a long list (DESIGN §7, PERF-FRONTEND-013): the window around the viewport plus overscan. */
function useWindow(total: number, columns: number, listRef: RefObject<HTMLUListElement | null>) {
  const enabled = total > WINDOW_AFTER;
  const [range, setRange] = useState({ start: 0, end: total });
  useEffect(() => {
    if (!enabled) return;
    let frame = 0;
    const calc = () => {
      frame = 0;
      const top = listRef.current?.getBoundingClientRect().top ?? 0;
      const first = Math.max(0, Math.floor(-top / ROW) - 12) * columns;
      const count = (Math.ceil(window.innerHeight / ROW) + 24) * columns;
      setRange({ start: first, end: Math.min(total, first + count) });
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(calc);
    };
    calc();
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule);
    return () => {
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [enabled, total, columns, listRef]);
  return enabled ? range : { start: 0, end: total };
}

interface Props {
  /** one entry per row: the upload shown and the other uploads of the same chapter (behind a disclosure) */
  rows: UploadRow[];
  progress: WorkProgress | undefined;
  onMark: (unit: Unit, read: boolean) => void;
  /** phase 3: download state and actions per row; absent when the work page has none */
  downloads?: {
    state: WorkDownloads;
    /** the unit whose E47 request is in flight */
    pending: string | null;
    onDownload: (unit: Unit) => void;
    onDelete: (unit: Unit) => void;
  };
}

export function ChapterList({ rows, progress, onMark, downloads }: Props) {
  const { t, tn, formatDate } = useT();
  const listRef = useRef<HTMLUListElement>(null);
  // The Download button unmounts when its job appears: focus moves to the row's state text (review S5).
  const focusUnit = useRef<string | null>(null);
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  // Rows with other uploads are taller than ROW, so windowing is for lists without them (the long 3asq ones).
  const duplicates = rows.some((r) => r.others.length > 0);
  const windowed = rows.length > WINDOW_AFTER && !duplicates;
  // Two columns on a wide screen; a row that can open downwards needs the full width of one.
  const columns = useMediaQuery(WIDE) && !duplicates && rows.length > 12 ? 2 : 1;
  const { start, end } = useWindow(windowed ? rows.length : 0, columns, listRef);

  useEffect(() => {
    const id = focusUnit.current;
    if (!id) return;
    const el = listRef.current?.querySelector<HTMLElement>(`[data-unit-state="${CSS.escape(id)}"]`);
    if (el) {
      focusUnit.current = null;
      el.focus();
    }
  });

  const label = (u: Unit): string => {
    if (u.title) return u.title;
    if (u.number) return t('work.chapter', { n: u.number });
    return t(
      u.unit_type === 'one_shot'
        ? 'work.unit.oneShot'
        : u.unit_type === 'special'
          ? 'work.unit.special'
          : 'work.unit.other',
    );
  };

  const row = (u: Unit, nested: boolean) => {
    const state = progress?.units[u.id]?.state ?? 'unread';
    const fraction = progress?.units[u.id]?.fraction ?? null;
    const text = label(u);
    const external = u.availability === 'external' && u.external_url;
    const readable = !u.missing && u.availability !== 'unavailable' && !external;
    const job = downloads?.state.jobsByUnit.get(u.id);
    const canDownload = downloads ? isDownloadable(u, downloads.state, downloads.state.jobsByUnit) : false;
    const canDelete = Boolean(downloads?.state.isOwner) && u.local !== 'none' && !u.missing;
    const body = (
      <>
        {nested ? null : (
          <span aria-hidden="true" className="w-12 shrink-0 text-end text-small text-text-muted tabular-nums">
            {u.number ?? ''}
          </span>
        )}
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-body">
            {u.title && u.number ? (
              <span className="sr-only">{t('work.chapter', { n: u.number })}: </span>
            ) : null}
            <bdi>{text}</bdi>
            {u.volume ? (
              <span className="text-text-muted"> · {t('work.volume', { n: u.volume })}</span>
            ) : null}
          </span>
          <span className="flex min-w-0 items-center gap-2 text-caption text-text-muted">
            <span className="min-w-0 truncate">
              {u.missing ? (
                t('work.unit.missing')
              ) : external ? (
                t('work.unit.external')
              ) : u.availability === 'unavailable' ? (
                t('work.unit.unavailable')
              ) : u.groups.length > 0 ? (
                <bdi dir="auto">{u.groups.join(' · ')}</bdi>
              ) : null}
            </span>
            {job || u.local !== 'none' ? (
              <span
                tabIndex={-1}
                data-unit-state={u.id}
                className="inline-flex shrink-0 items-center gap-1 outline-none"
              >
                {job ? (
                  job.state === 'queued' ? (
                    <Clock aria-hidden="true" size={14} strokeWidth={1.75} />
                  ) : job.state === 'waiting' ? (
                    <Pause aria-hidden="true" size={14} strokeWidth={1.75} />
                  ) : (
                    <Download aria-hidden="true" size={14} strokeWidth={1.75} />
                  )
                ) : u.local === 'ready' ? (
                  <HardDrive aria-hidden="true" size={14} strokeWidth={1.75} />
                ) : (
                  <Unplug aria-hidden="true" size={14} strokeWidth={1.75} />
                )}
                {job
                  ? t(`downloads.state.${job.state}` as 'downloads.state.queued')
                  : u.local === 'ready'
                    ? t('work.local.ready')
                    : t('work.local.unavailable')}
              </span>
            ) : null}
          </span>
        </span>
        {state === 'read' ? (
          <>
            <Check aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0 text-text-muted" />
            <span className="sr-only">{t('work.unit.read')}</span>
          </>
        ) : null}
        {state === 'partial' ? <span className="sr-only">{t('work.unit.partial')}</span> : null}
        {external ? (
          <ExternalLink
            aria-hidden="true"
            size={20}
            strokeWidth={1.75}
            className="shrink-0 text-text-muted"
          />
        ) : null}
        {u.published_at ? (
          <span className="shrink-0 text-caption text-text-muted tabular-nums">
            {formatDate(u.published_at, 'short')}
          </span>
        ) : null}
      </>
    );
    const rowClass = cx(
      'flex h-full min-w-0 flex-1 items-center gap-3 text-text no-underline',
      readable || external ? 'hover:bg-surface-sunk' : 'text-text-muted',
    );
    return (
      <div className="relative flex h-14 items-center">
        {external ? (
          <a href={u.external_url as string} target="_blank" rel="noopener noreferrer" className={rowClass}>
            {body}
          </a>
        ) : readable ? (
          <Link to={`/read/${u.id}`} className={rowClass}>
            {body}
          </Link>
        ) : (
          <div className={rowClass}>{body}</div>
        )}
        {downloads && !canDownload && readable ? (
          <span aria-hidden="true" className="size-11 shrink-0" />
        ) : null}
        {canDownload && downloads ? (
          <IconButton
            label={
              u.number
                ? t('work.download.unit', { n: u.number })
                : t('work.download.unitNamed', { title: text })
            }
            icon={Download}
            disabled={downloads.pending === u.id}
            onClick={() => {
              focusUnit.current = u.id;
              downloads.onDownload(u);
            }}
          />
        ) : null}
        {readable || canDelete ? (
          <ItemMenu
            label={t('work.unit.menu', { title: text })}
            actions={[
              ...(readable
                ? [
                    {
                      key: 'mark',
                      label: t(state === 'read' ? 'work.unit.markUnread' : 'work.unit.markRead'),
                      onSelect: () => onMark(u, state !== 'read'),
                    },
                  ]
                : []),
              ...(canDelete && downloads
                ? [
                    {
                      key: 'delete',
                      label: t('work.delete.file'),
                      danger: true,
                      onSelect: () => downloads.onDelete(u),
                    },
                  ]
                : []),
            ]}
          />
        ) : null}
        {job?.state === 'running' ? (
          <ProgressLine
            value={jobFraction(job)}
            label={t('downloads.progress.label')}
            className="absolute inset-x-0 bottom-0"
          />
        ) : state === 'partial' && fraction !== null ? (
          <ProgressLine
            value={fraction}
            label={t('work.unit.partial')}
            className="absolute inset-x-0 bottom-0"
          />
        ) : null}
      </div>
    );
  };

  return (
    <ul
      ref={listRef}
      className={cx('m-0 list-none p-0', columns === 2 && 'grid grid-cols-2 gap-x-10')}
      style={
        windowed
          ? {
              paddingBlockStart: (start / columns) * ROW,
              paddingBlockEnd: Math.ceil((rows.length - end) / columns) * ROW,
            }
          : undefined
      }
    >
      {(windowed ? rows.slice(start, end) : rows).map(({ rep, others }) => {
        const expanded = open.has(rep.id);
        const listId = `uploads-${rep.id}`;
        return (
          <li key={rep.id} className="border-b border-border">
            {row(rep, false)}
            {others.length > 0 ? (
              <div className="flex flex-col ps-15">
                <Button
                  variant="quiet"
                  size="sm"
                  className="w-fit"
                  aria-expanded={expanded}
                  aria-controls={listId}
                  aria-label={tn('work.uploads.moreFor', others.length, { chapter: rep.number ?? '' })}
                  onClick={() =>
                    setOpen((current) => {
                      const next = new Set(current);
                      if (next.has(rep.id)) next.delete(rep.id);
                      else next.add(rep.id);
                      return next;
                    })
                  }
                >
                  {tn('work.uploads.more', others.length)}
                  {expanded ? (
                    <ChevronUp aria-hidden="true" size={16} strokeWidth={1.75} />
                  ) : (
                    <ChevronDown aria-hidden="true" size={16} strokeWidth={1.75} />
                  )}
                </Button>
                {expanded ? (
                  <ul id={listId} className="m-0 list-none border-t border-border p-0">
                    {others.map((o) => (
                      <li key={o.id} className="border-b border-border last:border-b-0">
                        {row(o, true)}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
