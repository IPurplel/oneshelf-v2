import { useEffect, useState } from 'react';
import { useSession } from '../../api/session';
import type { Profile } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { SearchField } from '../../components/SearchField';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useAllSources, useHiddenSources, useSaveHiddenSources } from './hooks';
import { matchesName, SEARCH_FROM } from './sourceList';

interface Props {
  profile: Profile;
  open: boolean;
  onClose: () => void;
}

/** Owner-only: which sources one profile does not see at all (E45, decision O-8). A checked source is shown;
 * unchecking hides it (its works vanish from that profile's shelf and Home until it is shown again). */
export function HiddenSourcesEditor({ profile, open, onClose }: Props) {
  const { t } = useT();
  const own = useSession().data?.profile?.id;
  const sources = useAllSources();
  const hidden = useHiddenSources(profile.id, open);
  const save = useSaveHiddenSources(profile.id, own);
  const [picked, setPicked] = useState<string[] | null>(null);
  const [query, setQuery] = useState('');

  useEffect(() => {
    if (open) {
      setPicked(null);
      setQuery('');
    }
  }, [open]);

  const current = picked ?? hidden.data?.source_ids ?? [];
  const toggle = (id: string) =>
    setPicked(current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
  const ready = sources.isSuccess && hidden.isSuccess;

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t('settings.hidden.title', { name: profile.name })}
      description={t('settings.hidden.body')}
    >
      {sources.isError ? (
        <ErrorState error={sources.error} onRetry={() => sources.refetch()} />
      ) : hidden.isError ? (
        <ErrorState error={hidden.error} onRetry={() => hidden.refetch()} />
      ) : !ready ? (
        <Skeleton className="h-40 w-full" />
      ) : (
        <fieldset className="m-0 flex flex-col divide-y divide-border border-0 p-0">
          <legend className="sr-only">{t('settings.hidden.title', { name: profile.name })}</legend>
          {sources.data.items.length > SEARCH_FROM ? (
            <SearchField
              label={t('settingsSources.search')}
              value={query}
              onChange={setQuery}
              clearLabel={t('settingsSources.search.clear')}
              className="mb-2"
            />
          ) : null}
          {sources.data.items
            .filter((s) => matchesName(s, query))
            .map((source) => (
              <label key={source.id} className="flex min-h-11 items-center gap-3">
                <input
                  type="checkbox"
                  checked={!current.includes(source.id)}
                  onChange={() => toggle(source.id)}
                  className="size-5 accent-(--color-text)"
                />
                <span>
                  <bdi>{source.id === 'local' ? t('settings.sources.local.name') : source.name}</bdi>
                </span>
              </label>
            ))}
        </fieldset>
      )}
      {save.isError ? <ErrorState error={save.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          variant="primary"
          disabled={!ready}
          loading={save.isPending}
          onClick={() => save.mutate({ source_ids: current }, { onSuccess: onClose })}
        >
          {t('settings.hidden.save')}
        </Button>
      </div>
    </Sheet>
  );
}
