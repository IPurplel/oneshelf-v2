import { SlidersHorizontal } from 'lucide-react';
import { useId, useState } from 'react';
import { ErrorState } from '../../components/ErrorState';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { Switch } from '../settings/Switch';

/**
 * What the chapter list shows when several groups upload a chapter: settings someone changes once, so they stand behind
 * one button. The button names what is set.
 */
export function ListPreferences({
  groups,
  preferred,
  onPrefer,
  saving,
  saveError,
  showAll,
  onShowAll,
}: {
  groups: string[];
  preferred: string;
  onPrefer: (group: string) => void;
  saving: boolean;
  saveError: unknown;
  showAll: boolean;
  /** absent when no chapter has a second upload */
  onShowAll?: (value: boolean) => void;
}) {
  const { t } = useT();
  const id = useId();
  const [open, setOpen] = useState(false);
  const set = preferred || (showAll ? t('work.uploads.all') : '');

  return (
    <>
      {/* one element whether something is set or not: the focus comes back to it when the sheet closes */}
      <button
        type="button"
        aria-haspopup="dialog"
        aria-label={
          preferred ? t('work.group.set', { group: preferred }) : set ? undefined : t('work.group.label')
        }
        onClick={() => setOpen(true)}
        className={cx(
          'os-press inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-control',
          'text-small font-medium hover:bg-fill-strong',
          set ? 'bg-fill px-3' : 'bg-transparent',
        )}
      >
        <SlidersHorizontal aria-hidden="true" size={20} strokeWidth={1.75} className="shrink-0" />
        {set ? (
          <span dir="auto" className="os-title max-w-28 truncate sm:max-w-56">
            {set}
          </span>
        ) : null}
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={t('work.group.sheet')}>
        <div className="flex flex-col gap-2">
          <label htmlFor={id} className="text-small font-medium">
            {t('work.group.label')}
          </label>
          <select
            id={id}
            aria-describedby={`${id}-help`}
            value={preferred}
            disabled={saving}
            onChange={(event) => onPrefer(event.target.value)}
            className="min-h-11 w-full min-w-0 rounded-control border border-border-strong bg-surface px-3"
          >
            <option value="">{t('work.group.none')}</option>
            {groups.map((g) => (
              <option key={g} value={g} dir="auto">
                {g}
              </option>
            ))}
          </select>
          <p id={`${id}-help`} className="text-small text-text-muted">
            {t('work.group.help')}
          </p>
        </div>
        {onShowAll ? <Switch label={t('work.uploads.all')} checked={showAll} onChange={onShowAll} /> : null}
        {saveError ? <ErrorState error={saveError} /> : null}
      </Sheet>
    </>
  );
}
