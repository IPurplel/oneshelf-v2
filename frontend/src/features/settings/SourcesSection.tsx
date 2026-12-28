import { ChevronDown, CircleAlert, CircleCheck, CircleMinus, Hourglass, type LucideIcon } from 'lucide-react';
import { useContext, useId, useState } from 'react';
import type { AccessLevel, SourceInfo } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { SearchField } from '../../components/SearchField';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { useSources } from '../search/hooks';
import { useFilesSettings, useSaveFilesSettings } from './filesHooks';
import { useAllSources, usePatchSource, useRebuildCatalog } from './hooks';
import { GroupLevelContext, SettingGroup } from './SettingRow';
import { Switch } from './Switch';
import { matchesName, needsAttention, SEARCH_FROM, saysMore, sortByState } from './sourceList';

/** The level the source runs at: `settings.access` when offered, a stored `read` (not built) as `catalog` (what the
 * server runs it as), else the first (most conservative) choice. */
export const currentAccess = (source: SourceInfo): AccessLevel => {
  const value = source.settings.access === 'read' ? 'catalog' : source.settings.access;
  return source.access_levels.find((l) => l === value) ?? source.access_levels[0] ?? 'link';
};

/** Sources whose list of works is kept on the server and can be fetched again on request (E21). */
const REBUILDABLE = new Set(['gutenberg', 'openiti', 'pgau', 'scp', 'tomorrows']);

/** Owner: enable toggle, status in words, access level and per-source options (E19, E21). Everyone else
 * (`readOnly`): only the access level of the sources that have one, as words. No content ratings here (per profile). */
export function SourcesSection({ readOnly = false }: { readOnly?: boolean }) {
  const owner = useAllSources();
  const visible = useSources();
  const sources = readOnly ? visible : owner;
  if (sources.isPending) return <Skeleton className="h-40 w-full" />;
  if (sources.isError) return <ErrorState error={sources.error} onRetry={() => sources.refetch()} />;
  const items = readOnly ? sources.data.items.filter((s) => s.access_levels.length > 0) : sources.data.items;
  if (readOnly && items.length === 0) return null;
  return <SourceList items={items} readOnly={readOnly} />;
}

type Only = 'all' | 'attention' | 'off';

/** One row open at a time. The ones that need attention come first and the ones that are off last; with many, a search
 * box and the two states as filters. The owner also gets "n of N working" above the list. */
function SourceList({ items, readOnly }: { items: SourceInfo[]; readOnly: boolean }) {
  const { t, tn, formatNumber } = useT();
  const [openId, setOpenId] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [only, setOnly] = useState<Only>('all');
  // ordered once per visit: a row never jumps away from under the switch that changed it
  const [order] = useState(() => sortByState(items).map((s) => s.id));
  const working = items.filter((s) => s.status === 'ok').length;
  const attention = items.filter(needsAttention).length;
  const off = items.filter((s) => s.status === 'disabled').length;
  const long = items.length > SEARCH_FROM;
  const shown = order
    .map((id) => items.find((s) => s.id === id))
    .filter((s): s is SourceInfo => s !== undefined)
    .filter((s) => matchesName(s, query))
    .filter((s) => only === 'all' || (only === 'off' ? s.status === 'disabled' : needsAttention(s)));

  const filter = (value: Exclude<Only, 'all'>, count: number) =>
    count > 0 || only === value ? (
      <Chip
        label={t(`settingsSources.filter.${value}`, { n: formatNumber(count) })}
        selected={only === value}
        onToggle={() => setOnly(only === value ? 'all' : value)}
      />
    ) : null;

  const list = (
    <ul className="m-0 flex list-none flex-col divide-y divide-border p-0">
      {shown.map((source) => (
        <SourceRow
          key={source.id}
          source={source}
          readOnly={readOnly}
          open={openId === source.id}
          onToggle={() => setOpenId(openId === source.id ? null : source.id)}
        />
      ))}
    </ul>
  );
  const finder = long ? (
    <div className="flex flex-col gap-3">
      <SearchField
        label={t('settingsSources.search')}
        value={query}
        onChange={setQuery}
        clearLabel={t('settingsSources.search.clear')}
        className="max-w-md"
      />
      {!readOnly && attention + off > 0 ? (
        <div className="flex flex-wrap gap-2">
          {filter('attention', attention)}
          {filter('off', off)}
        </div>
      ) : null}
    </div>
  ) : null;
  const none = shown.length === 0 ? <p className="text-body">{t('settingsSources.noMatch')}</p> : null;

  if (readOnly)
    return (
      <div className="flex flex-col gap-3">
        {finder}
        {list}
        {none}
      </div>
    );
  return (
    <div className="flex flex-col gap-3">
      <p className="text-small text-text-muted">
        {tn('settingsSources.summary', working, { total: items.length })}
      </p>
      {finder}
      <SettingGroup>{list}</SettingGroup>
      {none}
    </div>
  );
}

const STATUS_ICON: Record<SourceInfo['status'], LucideIcon> = {
  ok: CircleCheck,
  disabled: CircleMinus,
  catalog_building: Hourglass,
  unavailable: CircleAlert,
};

/** The `local` source's name and attribution are the app's own words, so they follow the UI language (DESIGN §7). */
const useSourceLabels = (source: SourceInfo) => {
  const { t } = useT();
  return source.id === 'local'
    ? { name: t('settings.sources.local.name'), attribution: t('settings.sources.local.attribution') }
    : { name: source.name, attribution: source.attribution };
};

function SourceRow({
  source,
  readOnly,
  open,
  onToggle,
}: {
  source: SourceInfo;
  readOnly: boolean;
  open: boolean;
  onToggle: () => void;
}) {
  const { t } = useT();
  const toast = useToast();
  const patch = usePatchSource(source.id);
  const rebuild = useRebuildCatalog(source.id);
  const saver = source.settings.data_saver === true;
  const level = currentAccess(source);
  const labels = useSourceLabels(source);
  const panelId = useId();
  const Heading = useContext(GroupLevelContext) === 2 ? 'h2' : 'h3';

  if (readOnly) {
    return (
      <li className="flex flex-col gap-1 py-3">
        <Heading className="font-ui text-body font-medium [font-feature-settings:normal]">
          <bdi>{labels.name}</bdi>
        </Heading>
        <p className="text-body">{t(`settings.access.${level}`)}</p>
        <p className="text-small text-text-muted">
          {t(`settings.access.${level}.hint`, { source: source.name })}
        </p>
      </li>
    );
  }
  const StatusIcon = STATUS_ICON[source.status];
  return (
    <li className="flex flex-col">
      <div data-source-header className="relative flex min-h-14 items-center py-2">
        <div className="flex min-w-0 max-w-xl flex-1 items-center gap-3">
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <Heading className="font-ui text-body font-medium [font-feature-settings:normal]">
              <bdi>{labels.name}</bdi>
            </Heading>
            {/* a working site needs no line of its own: the count above says so, and a screen reader is still told */}
            <p
              className={cx(
                'text-small',
                source.status === 'ok' ? 'sr-only' : 'flex items-center gap-1.5',
                needsAttention(source) ? 'font-medium text-warning' : 'text-text-muted',
              )}
            >
              <StatusIcon aria-hidden="true" size={16} strokeWidth={1.75} className="shrink-0" />
              <span>{t(`settings.sources.status.${source.status}`)}</span>
            </p>
            {source.status_detail === 'tls' || source.status_detail === 'refused' ? (
              <p className="text-small text-text-muted">
                {t(`settings.sources.status.${source.status_detail}`)}
              </p>
            ) : null}
            {saysMore(labels.name, labels.attribution) ? (
              <p className="text-caption text-text-muted">
                <bdi>{labels.attribution}</bdi>
              </p>
            ) : null}
          </div>
          {/* the button's ::after covers the whole header, so the name, status and chevron are one target */}
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            aria-label={t('settingsSources.toggle', { source: labels.name })}
            onClick={onToggle}
            className="os-press inline-flex size-11 shrink-0 items-center justify-center rounded-control text-text transition-colors duration-(--dur-fast) ease-standard after:absolute after:inset-0 hover:bg-fill"
          >
            <ChevronDown
              aria-hidden="true"
              size={20}
              strokeWidth={1.75}
              className={cx(
                'transition-transform duration-(--dur-moderate) ease-standard',
                open && 'rotate-180',
              )}
            />
          </button>
        </div>
      </div>
      {patch.isError ? <ErrorState error={patch.error} /> : null}
      {rebuild.isError ? <ErrorState error={rebuild.error} /> : null}
      <div id={panelId} hidden={!open} className="flex flex-col gap-2 pb-4">
        {open ? (
          <>
            <Switch
              label={t('settings.sources.enabled')}
              accessibleName={`${labels.name}: ${t('settings.sources.enabled')}`}
              checked={source.enabled}
              disabled={patch.isPending}
              onChange={(enabled) => patch.mutate({ enabled })}
            />
            {source.access_levels.length > 0 ? (
              <AccessChoice
                source={source}
                level={level}
                disabled={patch.isPending}
                onPick={(access) => patch.mutate({ settings: { access } })}
              />
            ) : null}
            <DownloadPolicy source={source} />
            {source.id === 'mangadex' ? (
              <Switch
                label={t('settings.sources.dataSaver')}
                checked={saver}
                disabled={patch.isPending}
                onChange={(value) => patch.mutate({ settings: { data_saver: value } })}
              />
            ) : null}
            {REBUILDABLE.has(source.id) ? (
              <Button
                variant="secondary"
                size="sm"
                className="w-fit"
                loading={rebuild.isPending}
                onClick={() =>
                  rebuild.mutate(undefined, {
                    onSuccess: () => toast.confirm(t('settings.sources.rebuilding')),
                  })
                }
              >
                {t('settings.sources.rebuild')}
              </Button>
            ) : null}
          </>
        ) : null}
      </div>
    </li>
  );
}

/** link / catalogue / read in OneShelf: three radios, one sentence each (a segmented control has no room for the sentence). */
function AccessChoice({
  source,
  level,
  disabled,
  onPick,
}: {
  source: SourceInfo;
  level: AccessLevel;
  disabled: boolean;
  onPick: (level: AccessLevel) => void;
}) {
  const { t } = useT();
  const name = useId();
  return (
    <fieldset
      aria-label={t('settings.access.group', { source: source.name })}
      className="m-0 flex flex-col gap-1 border-0 p-0"
    >
      <legend className="mb-1 text-small font-medium" aria-hidden="true">
        {t('settings.access.label')}
      </legend>
      {source.access_levels.map((option) => (
        <label
          key={option}
          className="flex min-h-11 cursor-pointer items-start gap-3 rounded-control border border-transparent bg-fill px-3 py-2 has-[:checked]:border-text"
        >
          <input
            type="radio"
            name={`${name}-${source.id}`}
            checked={level === option}
            disabled={disabled}
            onChange={() => onPick(option)}
            className="mt-1 size-5 shrink-0 accent-(--color-text)"
          />
          <span className="flex min-w-0 flex-col">
            <span className="text-body font-medium">{t(`settings.access.${option}`)}</span>
            <span data-level-hint className="text-small text-text-muted">
              {t(`settings.access.${option}.hint`, { source: source.name })}
            </span>
          </span>
        </label>
      ))}
      <p data-access-terms className="text-small text-text-muted">
        {t('settings.access.terms', { source: source.name })}
      </p>
    </fieldset>
  );
}

/** O-16, owner only: may the server keep this source's units as files? `never` sources (WEBTOON, Tapas) have no
 * switch, only the reason; the imported-files source has nothing to download. */
function DownloadPolicy({ source }: { source: SourceInfo }) {
  const { t } = useT();
  const files = useFilesSettings();
  const save = useSaveFilesSettings();
  if (source.id === 'local') return null;
  if (source.downloads === 'never')
    return <p className="text-small text-text-muted">{t('settings.sources.downloads.never')}</p>;
  if (!files.data) return null;
  const current = files.data;
  return (
    <>
      <Switch
        label={t('settings.sources.downloads')}
        accessibleName={`${source.name}: ${t('settings.sources.downloads')}`}
        checked={source.downloads === 'allowed'}
        disabled={save.isPending}
        onChange={(allowed) =>
          save.mutate({ ...current, source_downloads: { ...current.source_downloads, [source.id]: allowed } })
        }
      />
      {save.isError ? (
        <p role="alert" className="text-small text-danger">
          {t('settings.sources.downloads.error')}
        </p>
      ) : null}
    </>
  );
}
