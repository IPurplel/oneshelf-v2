import { Upload, X } from 'lucide-react';
import { type ChangeEvent, useId, useRef, useState } from 'react';
import { ApiError, api } from '../../api/client';
import type { Direction, FileJob, ResolveResponse } from '../../api/types';
import { uploadFile } from '../../api/upload';
import { Button } from '../../components/Button';
import { IconButton } from '../../components/IconButton';
import { ProgressLine } from '../../components/ProgressLine';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import type { StringKey } from '../../i18n/strings';
import { importReasonKey, jobReasonKey, useImportJobs, useLocalWorks } from './importJobs';
import { SettingGroup, SettingRow } from './SettingRow';

type FileType = 'cbz' | 'epub' | 'pdf';
const TYPES: FileType[] = ['cbz', 'epub', 'pdf'];
const LANGUAGES = ['ar', 'en', 'fr', 'es', 'de', 'tr', 'fa', 'ru', 'id', 'it', 'ja', 'pt-br'];
const DIRECTIONS: Direction[] = ['rtl', 'ltr', 'vertical'];
const ARABIC = /[\u0600-\u06FF]/;

interface Entry {
  id: number;
  file: File;
  type: FileType;
  direction: Direction;
  language: string;
  /** source_key of an existing local work, '' = a new work */
  workKey: string;
  status: 'idle' | 'uploading' | 'sent' | 'failed' | 'cancelled';
  loaded: number;
  total: number;
  job: FileJob | null;
  error: unknown;
}

const stemOf = (name: string): string => {
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(0, dot) : name;
};

const typeOf = (name: string): FileType | null => {
  const ext = name.slice(name.lastIndexOf('.') + 1).toLowerCase();
  return (TYPES as string[]).includes(ext) ? (ext as FileType) : null;
};

/** Owner: choose CBZ / EPUB / PDF files, set each one's direction and language (guessed from the name), upload them
 * one at a time with a progress line (E54) and follow the import job (E46) (DESIGN §9: a determinate bar). */
export function ImportSection() {
  const { t, lang, formatPercent } = useT();
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const entriesRef = useRef<Entry[]>([]);
  const nextId = useRef(1);
  const controller = useRef<AbortController | null>(null);
  const [running, setRunning] = useState(false);
  const works = useLocalWorks();

  const update = (next: Entry[]) => {
    entriesRef.current = next;
    setEntries(next);
  };
  const patch = (id: number, change: Partial<Entry>) =>
    update(entriesRef.current.map((e) => (e.id === id ? { ...e, ...change } : e)));

  const names = new Intl.DisplayNames([lang], { type: 'language' });
  const languageName = (tag: string) => {
    try {
      return names.of(tag) ?? tag;
    } catch {
      return tag;
    }
  };

  const jobs = useImportJobs(entries.flatMap((e) => (e.job ? [e.job.id] : [])));

  const choose = (event: ChangeEvent<HTMLInputElement>) => {
    const chosen = Array.from(event.target.files ?? []);
    event.target.value = '';
    const added: Entry[] = [];
    for (const file of chosen) {
      const type = typeOf(file.name);
      if (!type) continue;
      const language = ARABIC.test(file.name) ? 'ar' : 'en';
      added.push({
        id: nextId.current++,
        file,
        type,
        direction: language === 'ar' ? 'rtl' : 'ltr',
        language,
        workKey: '',
        status: 'idle',
        loaded: 0,
        total: file.size,
        job: null,
        error: null,
      });
    }
    if (added.length) update([...entriesRef.current, ...added]);
  };

  const run = async () => {
    setRunning(true);
    try {
      for (const first of entriesRef.current.filter((e) => e.status === 'idle')) {
        const entry = entriesRef.current.find((e) => e.id === first.id);
        if (entry?.status !== 'idle') continue;
        const abort = new AbortController();
        controller.current = abort;
        patch(entry.id, { status: 'uploading', loaded: 0, error: null });
        try {
          let workId: string | undefined;
          if (entry.workKey) {
            const resolved = await api.post<ResolveResponse>('/api/works/resolve', {
              source_id: 'local',
              source_key: entry.workKey,
            });
            workId = resolved.work_id;
          }
          const query = new URLSearchParams({
            name: entry.file.name,
            type: entry.type,
            direction: entry.direction,
            language: entry.language,
          });
          if (workId) query.set('work_id', workId);
          const job = await uploadFile<FileJob>({
            url: `/api/files/imports?${query.toString()}`,
            file: entry.file,
            signal: abort.signal,
            onProgress: (loaded, total) => patch(entry.id, { loaded, total }),
          });
          patch(entry.id, { status: 'sent', job, loaded: entry.file.size });
        } catch (error) {
          if (error instanceof DOMException && error.name === 'AbortError') {
            patch(entry.id, { status: 'cancelled' });
            break; // cancel stops the queue; the files not yet sent stay ready
          }
          patch(entry.id, { status: 'failed', error });
        }
      }
    } finally {
      controller.current = null;
      setRunning(false);
    }
  };

  const idle = entries.filter((e) => e.status === 'idle').length;
  const selectClass = 'min-h-11 w-full rounded-control border border-border-strong bg-surface-sunk px-3';
  const options = (works.data?.items ?? []).filter((w) => w.source_id === 'local');

  return (
    <SettingGroup title={t('settingsServer.group.import')} description={t('import.hint')}>
      <SettingRow label={t('settingsServer.import.files')}>
        <div className="flex flex-wrap items-center gap-3">
          <input
            id={inputId}
            ref={input}
            type="file"
            multiple
            accept=".cbz,.epub,.pdf"
            aria-label={t('import.input')}
            onChange={choose}
            className="sr-only"
          />
          <Button variant="secondary" icon={Upload} onClick={() => input.current?.click()}>
            {t('import.choose')}
          </Button>
          {idle > 0 ? (
            <Button variant="primary" loading={running} onClick={() => void run()}>
              {t('import.upload')}
            </Button>
          ) : null}
        </div>
      </SettingRow>
      {entries.length > 0 ? (
        <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
          {entries.map((entry) => (
            <li key={entry.id} className="flex flex-col gap-3 py-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex min-w-0 flex-col">
                  <span className="break-words font-medium">
                    <bdi dir="auto">{stemOf(entry.file.name)}</bdi>
                  </span>
                  <span className="text-small text-text-muted">
                    {t(`import.type.${entry.type}` as StringKey)}
                  </span>
                </div>
                {entry.status === 'idle' ? (
                  <IconButton
                    icon={X}
                    label={t('import.file.remove', { name: entry.file.name })}
                    onClick={() => update(entriesRef.current.filter((e) => e.id !== entry.id))}
                  />
                ) : null}
              </div>
              {entry.status === 'idle' ? (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {entry.type !== 'epub' ? (
                    <label className="flex flex-col gap-1 text-small font-medium">
                      {t('import.file.direction')}
                      <select
                        className={selectClass}
                        value={entry.direction}
                        onChange={(e) => patch(entry.id, { direction: e.target.value as Direction })}
                      >
                        {DIRECTIONS.map((d) => (
                          <option key={d} value={d}>
                            {t(`import.direction.${d}` as StringKey)}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : null}
                  <label className="flex flex-col gap-1 text-small font-medium">
                    {t('import.file.language')}
                    <select
                      className={selectClass}
                      value={entry.language}
                      onChange={(e) => patch(entry.id, { language: e.target.value })}
                    >
                      {LANGUAGES.map((tag) => (
                        <option key={tag} value={tag}>
                          {languageName(tag)}
                        </option>
                      ))}
                    </select>
                  </label>
                  {options.length > 0 ? (
                    <label className="flex flex-col gap-1 text-small font-medium sm:col-span-2">
                      {t('import.file.work')}
                      <select
                        className={selectClass}
                        value={entry.workKey}
                        onChange={(e) => patch(entry.id, { workKey: e.target.value })}
                      >
                        <option value="">{t('import.file.work.new')}</option>
                        {options.map((w) => (
                          <option key={w.source_key} value={w.source_key}>
                            {w.title}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : null}
                </div>
              ) : null}
              {entry.status === 'uploading' ? (
                <div className="flex flex-col gap-2">
                  <p role="status" className="text-small">
                    {t('import.progress', {
                      percent: formatPercent(entry.total ? entry.loaded / entry.total : 0),
                    })}
                  </p>
                  <ProgressLine
                    value={entry.total ? entry.loaded / entry.total : 0}
                    label={stemOf(entry.file.name)}
                  />
                  <Button
                    variant="quiet"
                    size="sm"
                    className="w-fit"
                    onClick={() => controller.current?.abort()}
                  >
                    {t('import.cancel')}
                  </Button>
                </div>
              ) : null}
              {entry.status === 'cancelled' ? (
                <div className="flex flex-wrap items-center gap-3">
                  <p className="text-small text-text-muted">{t('import.state.uploadCancelled')}</p>
                  <Button
                    variant="quiet"
                    size="sm"
                    onClick={() => patch(entry.id, { status: 'idle', loaded: 0, error: null })}
                  >
                    {t('import.upload.again')}
                  </Button>
                </div>
              ) : null}
              {entry.status === 'failed' ? <Failure error={entry.error} /> : null}
              {entry.status === 'sent' && entry.job ? (
                <JobLine job={jobs.get(entry.job.id) ?? entry.job} />
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </SettingGroup>
  );
}

function Failure({ error }: { error: unknown }) {
  const { t } = useT();
  const reason =
    error instanceof ApiError && error.code === 'IMPORT_INVALID' && error.body?.reason
      ? t(`import.reason.${importReasonKey(error.body?.reason)}` as StringKey)
      : errorText(error, t);
  return (
    <p role="alert" className="text-small">
      <span className="font-medium">{t('import.state.failed')}</span> {reason}
    </p>
  );
}

function JobLine({ job }: { job: FileJob }) {
  const { t } = useT();
  if (job.state === 'failed')
    return (
      <p role="alert" className="text-small">
        <span className="font-medium">{t('import.state.failed')}</span>{' '}
        {t(`import.reason.${jobReasonKey(job)}` as StringKey)}
      </p>
    );
  const key =
    job.state === 'queued' ||
    job.state === 'running' ||
    job.state === 'waiting' ||
    job.state === 'done' ||
    job.state === 'cancelled'
      ? job.state
      : 'queued';
  return (
    <p role="status" className="text-small text-text-muted">
      {t(`import.state.${key}` as StringKey)}
    </p>
  );
}
