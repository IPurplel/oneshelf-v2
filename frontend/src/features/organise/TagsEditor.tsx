import { type FormEvent, Fragment, useId, useState } from 'react';
import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { normalizeDigits } from '../../lib/digits';
import { useAllTags, useSetWorkTags, useWorkTags } from './hooks';

const SUGGESTIONS = 6;
const HEADING = 'font-ui text-small font-normal text-text-muted';
const key = (name: string) => name.normalize('NFKC').toLocaleLowerCase();

/** This work's tags as words; "Edit" opens removable chips and a field to add one (Enter). Every change PUTs the full
 * set (E87). */
export function TagsEditor({ workId }: { workId: string }) {
  const { t, lang } = useT();
  const own = useWorkTags(workId);
  const all = useAllTags();
  const save = useSetWorkTags(workId);
  const [draft, setDraft] = useState('');
  // the chips and the field are opened by a button: most visits only read the tags
  const [editing, setEditing] = useState(false);
  const bodyId = useId();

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
        <h3 className={HEADING}>{t('organise.tags.title')}</h3>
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

  const words = new Intl.ListFormat(lang === 'ar' ? 'ar-u-nu-latn' : 'en', {
    type: 'unit',
    style: 'short',
  }).formatToParts(names);

  return (
    <div className="flex flex-col">
      <h3 className={HEADING}>{t('organise.tags.title')}</h3>
      <div id={bodyId} className="flex flex-col gap-2">
        {!names.length ? (
          <p className="text-small text-text-muted">{t('organise.tags.none')}</p>
        ) : editing ? (
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0 pt-1">
            {names.map((name) => (
              <li key={name}>
                <Chip
                  label={name}
                  className="max-w-full wrap-anywhere"
                  onRemove={() => save.mutate(names.filter((n) => n !== name))}
                  removeLabel={t('organise.tags.remove', { name })}
                />
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-small text-text wrap-anywhere">
            {words.map((part, i) =>
              part.type === 'element' ? (
                // biome-ignore lint/suspicious/noArrayIndexKey: parts are positional and never reorder
                <bdi key={i}>{part.value}</bdi>
              ) : (
                // biome-ignore lint/suspicious/noArrayIndexKey: parts are positional and never reorder
                <Fragment key={i}>{part.value}</Fragment>
              ),
            )}
          </p>
        )}
        {editing ? (
          <>
            <form onSubmit={submit}>
              <Field
                label={t('organise.tags.add')}
                hint={t('organise.tags.hint')}
                value={draft}
                onChange={(v) => setDraft(normalizeDigits(v))}
                maxLength={40}
                autoFocus
                error={save.isError ? errorText(save.error, t) : null}
              />
            </form>
            {suggestions.length ? (
              <fieldset className="m-0 flex min-w-0 flex-wrap gap-2 border-0 p-0">
                <legend className="sr-only">{t('organise.tags.suggestions')}</legend>
                {suggestions.map((s) => (
                  <Chip
                    key={s.id}
                    label={s.name}
                    className="max-w-full wrap-anywhere py-1"
                    selected={false}
                    onToggle={() => add(s.name)}
                  />
                ))}
              </fieldset>
            ) : null}
          </>
        ) : save.isError ? (
          <ErrorState error={save.error} />
        ) : null}
      </div>
      <button
        type="button"
        aria-expanded={editing}
        aria-controls={bodyId}
        onClick={() => setEditing((v) => !v)}
        className="os-press min-h-11 self-start rounded-control text-start text-small font-medium underline underline-offset-3 hover:bg-fill"
      >
        {t(editing ? 'organise.tags.done' : names.length ? 'organise.tags.edit' : 'organise.tags.add')}
      </button>
    </div>
  );
}
