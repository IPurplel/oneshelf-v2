import {
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  ExternalLink,
  HardDrive,
  Pause,
  Search,
  Unplug,
} from 'lucide-react';
import { type FormEvent, Fragment, type ReactNode, type RefObject, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import type { Unit, WorkProgress } from '../../api/types';
import { Button } from '../../components/Button';
import { IconButton } from '../../components/IconButton';
import { PlaceLine } from '../../components/PlaceLine';
import { ProgressLine } from '../../components/ProgressLine';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { normalizeDigits } from '../../lib/digits';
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
  /** the chapter the reader is in: marked in words */
  currentId?: string;
  /** chapters that arrived since the last visit (a followed work) */
  newIds?: ReadonlySet<string>;
  /** what stands at the start and the end of the one line of controls above the list */
  toolbar?: ReactNode;
  actions?: ReactNode;
  /** phase 3: download state and actions per row; absent when the work page has none */
  downloads?: {
    state: WorkDownloads;
    /** the unit whose E47 request is in flight */
    pending: string | null;
    onDownload: (unit: Unit) => void;
    onDelete: (unit: Unit) => void;
  };
}

/** From here a list is long enough to need a way to jump into it. */
const JUMP_AFTER = 30;

export function ChapterList({
  rows,
  progress,
  onMark,
  currentId,
  newIds,
  toolbar,
  actions,
  downloads,
}: Props) {
  const { t, tn, lang, formatDate } = useT();
  const groupList = new Intl.ListFormat(lang, { style: 'narrow', type: 'unit' });
  const listRef = useRef<HTMLUListElement>(null);
  // The Download button unmounts when its job appears: focus moves to the row's state text (review S5).
  const focusUnit = useRef<string | null>(null);
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const [query, setQuery] = useState('');
  const [missed, setMissed] = useState(false);
  // the row a jump goes to: focused as soon as it is mounted (a windowed list mounts it after the scroll)
  const jumpUnit = useRef<string | null>(null);
  // Rows with other uploads are taller than ROW, so windowing is for lists without them (the long 3asq ones).
  const duplicates = rows.some((r) => r.others.length > 0);
  const windowed = rows.length > WINDOW_AFTER && !duplicates;
  // Two columns on a wide screen; a row that can open downwards needs the full width of one.
  const columns = useMediaQuery(WIDE) && !duplicates && rows.length > 12 ? 2 : 1;
  const { start, end } = useWindow(windowed ? rows.length : 0, columns, listRef);

  useEffect(() => {
    const id = jumpUnit.current;
    if (!id) return;
    const el = listRef.current?.querySelector<HTMLElement>(`[data-unit-row="${CSS.escape(id)}"]`);
    if (el) {
      jumpUnit.current = null;
      el.focus({ preventScroll: true });
      el.scrollIntoView?.({ block: 'center' });
    }
  });

  const jump = (event: FormEvent) => {
    event.preventDefault();
    const wanted = Number(normalizeDigits(query).trim().replace(',', '.'));
    const index = query.trim() ? rows.findIndex((r) => Number(r.rep.number ?? Number.NaN) === wanted) : -1;
    setMissed(index < 0);
    const found = rows[index];
    if (!found) return;
    jumpUnit.current = found.rep.id;
    if (windowed && listRef.current) {
      const top = listRef.current.getBoundingClientRect().top + window.scrollY;
      window.scrollTo({ top: top + Math.floor(index / columns) * ROW - window.innerHeight / 3 });
    }
    // the same number again must still move: no state changes then
    requestAnimationFrame(() => {
      const el = listRef.current?.querySelector<HTMLElement>(`[data-unit-row="${CSS.escape(found.rep.id)}"]`);
      if (el && jumpUnit.current === found.rep.id) {
        jumpUnit.current = null;
        el.focus({ preventScroll: true });
        el.scrollIntoView?.({ block: 'center' });
      }
    });
  };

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
    const current = u.id === currentId;
    const status = u.missing
      ? t('work.unit.missing')
      : external
        ? t('work.unit.external')
        : u.availability === 'unavailable'
          ? t('work.unit.unavailable')
          : null;
    const facts: ReactNode[] = [];
    if (current)
      facts.push(<span className="shrink-0 font-semibold text-text">{t('work.unit.current')}</span>);
    if (u.volume) facts.push(<span className="shrink-0">{t('work.volume', { n: u.volume })}</span>);
    if (newIds?.has(u.id) && state === 'unread')
      facts.push(<span className="shrink-0 font-semibold text-text">{t('work.unit.new')}</span>);
    if (status) facts.push(<span className="min-w-0 truncate">{status}</span>);
    if (job || u.local !== 'none')
      facts.push(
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
        </span>,
      );
    if (u.published_at)
      facts.push(<span className="shrink-0 tabular-nums">{formatDate(u.published_at, 'short')}</span>);
    if (!status && u.groups.length > 0)
      facts.push(
        <bdi dir="auto" className="min-w-0 truncate">
          {groupList.format(u.groups)}
        </bdi>,
      );
    const body = (
      <>
        <span className="flex min-w-0 flex-1 flex-col">
          <span
            className={cx(
              'flex min-w-0 items-baseline gap-2 text-body',
              current && 'font-semibold',
              state === 'read' && 'text-text-muted',
            )}
          >
            {u.title && u.number && !nested ? (
              <>
                <span aria-hidden="true" dir="ltr" className="shrink-0 text-text-muted tabular-nums">
                  {u.number}
                </span>
                <span className="sr-only">{t('work.chapter', { n: u.number })}: </span>
              </>
            ) : null}
            {/* cut at the end of the title's own language, not at the page's */}
            <bdi dir="auto" className="min-w-0 truncate">
              {text}
            </bdi>
          </span>{' '}
          <span className="flex min-w-0 items-center gap-3 overflow-hidden text-caption text-text-muted">
            {facts.map((fact, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: a row's facts are positional
              <Fragment key={i}>{fact} </Fragment>
            ))}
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
      </>
    );
    const rowClass = cx(
      'flex h-full min-w-0 flex-1 items-center gap-3 rounded-control px-2 text-text no-underline',
      readable || external ? 'hover:bg-fill' : 'text-text-muted',
    );
    return (
      <div className="relative flex h-14 items-center">
        {current ? (
          <span
            aria-hidden="true"
            data-ribbon=""
            className="os-ribbon-side absolute -start-4 inset-y-0 my-auto"
          />
        ) : null}
        {external ? (
          <a
            href={u.external_url as string}
            target="_blank"
            rel="noopener noreferrer"
            data-unit-row={u.id}
            className={rowClass}
          >
            {body}
          </a>
        ) : readable ? (
          <Link
            to={`/read/${u.id}`}
            data-unit-row={u.id}
            aria-current={current ? 'true' : undefined}
            className={rowClass}
          >
            {body}
          </Link>
        ) : (
          <div data-unit-row={u.id} tabIndex={-1} className={rowClass}>
            {body}
          </div>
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
            tipAtEnd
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
          // the reading line without its ribbon: in a list the ribbon comes in from the side, once
          <div className="pointer-events-none absolute inset-x-0 bottom-0">
            <PlaceLine value={fraction} label={t('work.unit.partial')} ribbon={false} />
          </div>
        ) : null}
      </div>
    );
  };

  const list = (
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
              <div className="flex flex-col ps-4">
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

  const jumpable = rows.length > JUMP_AFTER;
  return (
    <>
      <div className="flex min-h-11 flex-wrap items-center gap-x-1 gap-y-1 border-b border-border pb-1">
        {toolbar}
        {jumpable ? (
          <form onSubmit={jump} className="flex items-center gap-1">
            <input
              aria-label={t('work.jump.label')}
              placeholder={t('work.jump.field')}
              value={query}
              inputMode="decimal"
              dir="auto"
              autoComplete="off"
              onChange={(event) => {
                setQuery(event.target.value);
                setMissed(false);
              }}
              className="min-h-11 w-18 rounded-control border border-border-strong bg-surface px-1 text-center tabular-nums"
            />
            <IconButton type="submit" label={t('work.jump.label')} icon={Search} />
          </form>
        ) : null}
        <div className="ms-auto flex min-w-0 flex-wrap items-center justify-end">{actions}</div>
        {jumpable ? (
          <p role="status" className={missed ? 'basis-full text-small text-text-muted' : 'sr-only'}>
            {missed ? t('work.jump.missing') : ''}
          </p>
        ) : null}
      </div>
      {list}
    </>
  );
}
