import type { SourceInfo } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useSources } from '../search/hooks';
import { usePatchSource, useRebuildCatalog } from './hooks';
import { Switch } from './Switch';

/** Owner-only: enable toggle, status in words, per-source options (E19, E21). No content ratings here (per profile). */
export function SourcesSection() {
  const { t } = useT();
  const sources = useSources();
  if (sources.isPending) return <Skeleton className="h-40 w-full" />;
  if (sources.isError) return <ErrorState error={sources.error} onRetry={() => sources.refetch()} />;
  return (
    <ul className="m-0 list-none border-t border-border p-0">
      {sources.data.items.map((source) => (
        <SourceRow key={source.id} source={source} />
      ))}
    </ul>
  );
}

function SourceRow({ source }: { source: SourceInfo }) {
  const { t } = useT();
  const toast = useToast();
  const patch = usePatchSource(source.id);
  const rebuild = useRebuildCatalog();
  const saver = source.settings.data_saver === true;
  return (
    <li className="flex flex-col gap-2 border-b border-border py-4">
      <h3 className="text-lead font-medium">
        <bdi>{source.name}</bdi>
      </h3>
      <Switch
        label={t('settings.sources.enabled')}
        accessibleName={`${source.name}: ${t('settings.sources.enabled')}`}
        checked={source.enabled}
        disabled={patch.isPending}
        onChange={(enabled) => patch.mutate({ enabled })}
      />
      <p className="text-small">
        {t(`settings.sources.status.${source.status}`)}
        {source.status_detail ? <span className="block text-text-muted">{source.status_detail}</span> : null}
      </p>
      <p className="text-caption text-text-muted">
        <bdi>{source.attribution}</bdi>
      </p>
      {source.id === 'mangadex' ? (
        <Switch
          label={t('settings.sources.dataSaver')}
          checked={saver}
          disabled={patch.isPending}
          onChange={(value) => patch.mutate({ settings: { data_saver: value } })}
        />
      ) : null}
      {source.id === 'gutenberg' ? (
        <Button
          variant="secondary"
          size="sm"
          className="w-fit"
          loading={rebuild.isPending}
          onClick={() =>
            rebuild.mutate(undefined, { onSuccess: () => toast.confirm(t('settings.sources.rebuilding')) })
          }
        >
          {t('settings.sources.rebuild')}
        </Button>
      ) : null}
      {patch.isError ? <ErrorState error={patch.error} /> : null}
      {rebuild.isError ? <ErrorState error={rebuild.error} /> : null}
    </li>
  );
}
