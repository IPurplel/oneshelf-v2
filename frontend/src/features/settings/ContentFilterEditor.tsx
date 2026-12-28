import { useEffect, useState } from 'react';
import { useSession } from '../../api/session';
import type { ContentRating, Profile } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { useMeSettings, useSources } from '../search/hooks';
import { useContentFilter, useSaveContentFilter } from './hooks';

const RATINGS: ContentRating[] = ['safe', 'suggestive', 'erotica', 'pornographic'];
const ADULT: ContentRating[] = ['erotica', 'pornographic'];

interface Props {
  profile: Profile;
  open: boolean;
  onClose: () => void;
}

/** Owner-only: which MangaDex ratings one profile sees (E41 / E42). At least one is required. */
export function ContentFilterEditor({ profile, open, onClose }: Props) {
  const { t, tn } = useT();
  const me = useSession().data?.profile;
  const own = me?.id;
  const limit = useMeSettings(me?.is_owner === false).data?.content_filter.mangadex;
  // someone who adds their own family can allow no more than the owner allowed them; the server enforces it (§4.6)
  const offered = me?.is_owner ? RATINGS : RATINGS.filter((r) => limit?.includes(r));
  const filter = useContentFilter(profile.id, open);
  const sources = useSources();
  const save = useSaveContentFilter(profile.id, own);
  const [picked, setPicked] = useState<ContentRating[] | null>(null);

  useEffect(() => {
    if (open) setPicked(null);
  }, [open]);

  const current = picked ?? filter.data?.mangadex ?? [];
  const unrated = (sources.data?.items ?? []).filter((s) => !s.rated);
  const toggle = (rating: ContentRating) => {
    const set = new Set(current);
    if (set.has(rating)) set.delete(rating);
    else set.add(rating);
    setPicked(RATINGS.filter((r) => set.has(r)));
  };

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t('settings.filterEditor.title', { name: profile.name })}
      description={t('settings.filterEditor.body')}
    >
      {filter.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : filter.isError ? (
        <ErrorState error={filter.error} onRetry={() => filter.refetch()} />
      ) : (
        <fieldset className="m-0 flex flex-col divide-y divide-border border-0 p-0">
          <legend className="sr-only">{t('settings.filterEditor.title', { name: profile.name })}</legend>
          {offered.map((rating) => (
            <label key={rating} className="flex min-h-12 items-center gap-3">
              <input
                type="checkbox"
                checked={current.includes(rating)}
                onChange={() => toggle(rating)}
                className="size-5 accent-(--color-text)"
              />
              <span>
                {t(`settings.rating.${rating}`)}
                {ADULT.includes(rating) ? (
                  <span className="text-small text-text-muted"> ({t('settings.rating.adult')})</span>
                ) : null}
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {filter.isSuccess && current.length === 0 ? (
        <p role="alert" className="text-small text-danger">
          {t('settings.filterEditor.none')}
        </p>
      ) : null}
      {unrated.length > 0 ? (
        // many sites have none: one line says how many, the names are behind it
        <details className="text-small text-text-muted">
          <summary className="min-h-11 cursor-pointer py-3">
            {tn('settings.filterEditor.unrated', unrated.length)}
          </summary>
          <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0">
            {unrated.map((s) => (
              <li key={s.id}>
                <bdi>{s.id === 'local' ? t('settings.sources.local.name') : s.name}</bdi>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {save.isError ? <ErrorState error={save.error} /> : null}
      <div className="flex justify-end gap-2">
        <Button variant="quiet" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          variant="primary"
          disabled={current.length === 0 || !filter.isSuccess}
          loading={save.isPending}
          onClick={() => save.mutate({ mangadex: current }, { onSuccess: onClose })}
        >
          {t('settings.filterEditor.save')}
        </Button>
      </div>
    </Sheet>
  );
}
