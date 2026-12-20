import { useEffect, useState } from 'react';
import type { SourceInfo } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { useUpdateSettings } from '../settings/hooks';

interface Props {
  open: boolean;
  onClose: () => void;
  available: SourceInfo[];
  /** the profile's saved choice; null = every site */
  chosenIds: string[] | null;
}

/** A checklist of every site with new releases. Save sends the ticked ids in tick order; "Use all sites" sends null. */
export function ChooseSitesSheet({ open, onClose, available, chosenIds }: Props) {
  const { t } = useT();
  const save = useUpdateSettings();
  const [draft, setDraft] = useState<string[]>([]);
  const availableKey = available.map((s) => s.id).join(',');
  // biome-ignore lint/correctness/useExhaustiveDependencies: reset the draft each time the sheet opens
  useEffect(() => {
    if (!open) return;
    // only sites the sheet shows: a saved id the owner has since hidden or turned off could never be unticked
    const shown = available.map((s) => s.id);
    setDraft((chosenIds ?? shown).filter((id) => shown.includes(id)));
    save.reset();
  }, [open]);

  const toggle = (id: string) => setDraft((d) => (d.includes(id) ? d.filter((x) => x !== id) : [...d, id]));
  const done = { onSuccess: onClose };

  return (
    <Sheet open={open} onClose={onClose} title={t('discover.choose')} description={t('discover.choose.body')}>
      {available.length === 0 ? (
        <p className="text-body text-text-muted">{t('discover.choose.none')}</p>
      ) : (
        <fieldset key={availableKey} className="m-0 flex flex-col gap-1 border-0 p-0">
          <legend className="sr-only">{t('discover.choose')}</legend>
          {available.map((source) => (
            <label key={source.id} className="flex min-h-11 items-center gap-3">
              <input
                type="checkbox"
                checked={draft.includes(source.id)}
                onChange={() => toggle(source.id)}
                className="size-5 accent-(--color-text)"
              />
              <span>
                <bdi>{source.name}</bdi>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {chosenIds === null ? (
        <p className="text-small text-text-muted">{t('discover.choose.allNote')}</p>
      ) : null}
      {save.isError ? <ErrorState error={save.error} /> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button
          variant="quiet"
          disabled={save.isPending}
          onClick={() => save.mutate({ discover_sources: null }, done)}
        >
          {t('discover.choose.all')}
        </Button>
        <Button variant="quiet" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button
          variant="primary"
          loading={save.isPending}
          onClick={() => save.mutate({ discover_sources: draft }, done)}
        >
          {t('discover.choose.save')}
        </Button>
      </div>
    </Sheet>
  );
}
