import { type FormEvent, useState } from 'react';
import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { normalizeDigits } from '../../lib/digits';
import { useAllTags, useSetWorkTags, useWorkTags } from './hooks';

const SUGGESTIONS = 6;
const key = (name: string) => name.normalize('NFKC').toLocaleLowerCase();

/** Removable chips for this work's tags and a field to add one (Enter); every change PUTs the full set (E87). */
export function TagsEditor({ workId }: { workId: string }) {
  const { t } = useT();
  const own = useWorkTags(workId);
  const all = useAllTags();
  const save = useSetWorkTags(workId);
  const [draft, setDraft] = useState('');

  // every change sends the whole set: the next one builds on the one still on its way
  const names = save.isPending ? save.variables : (own.data?.tags ?? []).map((x) => x.name);

  const add = (raw: string) => {
    const name = raw.trim().normalize('NFC');
    if (!name || names.some((n) => key(n) === key(name))) return;
    // a tag that could not be saved goes back to the field
    save.mutate([...names, name], { onError: () => setDraft((now) => now || name) });
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add(draft);
    setDraft('');
  };

  // without the current set a new tag would replace the others
  if (!own.data)
    return (
      <div className="flex flex-col gap-2">
        <h3 className="text-small text-text-muted">{t('organise.tags.title')}</h3>
        {own.isError ? (
          <ErrorState error={own.error} onRetry={() => own.refetch()} />
        ) : (
          <Skeleton className="h-11 w-full" />
        )}
      </div>
    );

  const q = key(draft.trim());
  const suggestions = (all.data?.items ?? [])
    .filter((x) => !names.some((n) => key(n) === key(x.name)) && (!q || key(x.name).includes(q)))
    .slice(0, SUGGESTIONS);

  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-small text-text-muted">{t('organise.tags.title')}</h3>
      {names.length ? (
        <ul className="flex flex-wrap gap-2">
          {names.map((name) => (
            <li key={name}>
              <Chip
                label={name}
                onRemove={() => save.mutate(names.filter((n) => n !== name))}
                removeLabel={t('organise.tags.remove', { name })}
              />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-small text-text-muted">{t('organise.tags.none')}</p>
      )}
      <form onSubmit={submit}>
        <Field
          label={t('organise.tags.add')}
          hint={t('organise.tags.hint')}
          value={draft}
          onChange={(v) => setDraft(normalizeDigits(v))}
          maxLength={40}
          error={save.isError ? errorText(save.error, t) : null}
        />
      </form>
      {suggestions.length ? (
        <fieldset className="m-0 flex min-w-0 flex-wrap gap-2 border-0 p-0">
          <legend className="sr-only">{t('organise.tags.suggestions')}</legend>
          {suggestions.map((s) => (
            <Chip key={s.id} label={s.name} selected={false} onToggle={() => add(s.name)} />
          ))}
        </fieldset>
      ) : null}
    </div>
  );
}
