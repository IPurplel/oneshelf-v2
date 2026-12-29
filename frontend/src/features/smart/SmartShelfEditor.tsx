import { type ReactNode, useRef, useState } from 'react';
import { ApiError } from '../../api/client';
import type { ContentType, Id, SmartQuery, SmartShelf, SmartSort, SmartState } from '../../api/types';
import { useToast } from '../../app/toast';
import { Button } from '../../components/Button';
import { Chip } from '../../components/Chip';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Segmented } from '../../components/Segmented';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { errorText } from '../../i18n/errors';
import { emptyQuery, newOpId, useFilterChoices, useSmartMutations, useSmartPreview } from './hooks';

const STATES: SmartState[] = ['unread', 'reading', 'completed'];
const TYPES: Exclude<ContentType, 'unknown'>[] = [
  'manga',
  'manhwa',
  'manhua',
  'comic',
  'book',
  'novel',
  'paper',
  'other',
];
const SORTS: SmartSort[] = ['recent', 'title', 'added', 'progress'];
const NAME_ERRORS = new Set(['NAME_TAKEN', 'VALIDATION_FAILED']);

const toggle = <T,>(list: T[], value: T): T[] =>
  list.includes(value) ? list.filter((v) => v !== value) : [...list, value];

interface EditorProps {
  open: boolean;
  onClose: () => void;
  /** null = a new shelf */
  shelf: SmartShelf | null;
  /** after a delete (the screen leaves the shelf) */
  onDeleted?: () => void;
}

/** Create or edit a smart shelf: a Sheet that reads as one sentence about which works it takes, with a live match count
 * (DESIGN §7 "Collections"). */
export function SmartShelfEditor({ open, onClose, shelf, onDeleted }: EditorProps) {
  const { t } = useT();
  return (
    <Sheet open={open} onClose={onClose} title={t(shelf ? 'smart.editor.edit' : 'smart.editor.new')}>
      <EditorBody shelf={shelf} onClose={onClose} onDeleted={onDeleted} />
    </Sheet>
  );
}

function EditorBody({ shelf, onClose, onDeleted }: Pick<EditorProps, 'shelf' | 'onClose' | 'onDeleted'>) {
  const { t, tn } = useT();
  const toast = useToast();
  const { create, patch, remove } = useSmartMutations();
  const choices = useFilterChoices(true);
  const opId = useRef(newOpId());
  const [name, setName] = useState(shelf?.name ?? '');
  const [query, setQuery] = useState<SmartQuery>(shelf?.query ?? emptyQuery());
  const [localError, setLocalError] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const preview = useSmartPreview(query, true);

  const set = (patchQuery: Partial<SmartQuery>) => setQuery((q) => ({ ...q, ...patchQuery }));
  const saving = create.isPending || patch.isPending;
  const saveError = create.error ?? patch.error;
  const nameError =
    localError ??
    (saveError instanceof ApiError && NAME_ERRORS.has(saveError.code) ? errorText(saveError, t) : null);

  const save = () => {
    const trimmed = name.trim();
    if (trimmed === '') {
      setLocalError(t('smart.editor.nameRequired'));
      return;
    }
    setLocalError(null);
    const onSuccess = () => {
      toast.confirm(t('smart.toast.saved'));
      onClose();
    };
    if (shelf) patch.mutate({ id: shelf.id, body: { name: trimmed, query } }, { onSuccess });
    else create.mutate({ op_id: opId.current, name: trimmed, query }, { onSuccess });
  };

  // a yes/no question is one line: its words, then the choice
  const tri = (label: string, key: 'on_shelf' | 'favorite' | 'has_note' | 'has_annotations') => (
    <Segmented
      className="flex-row! flex-wrap items-center justify-between gap-x-3!"
      label={label}
      value={query[key] === null ? 'any' : query[key] ? 'yes' : 'no'}
      options={[
        { value: 'any', label: t('smart.tri.any') },
        { value: 'yes', label: t('smart.tri.yes') },
        { value: 'no', label: t('smart.tri.no') },
      ]}
      onChange={(v) => set({ [key]: v === 'any' ? null : v === 'yes' })}
    />
  );

  const tagGroup = (label: string, key: 'tags_all' | 'tags_any' | 'tags_none') =>
    choices.tags.length > 0 ? (
      <Group label={label}>
        {choices.tags.map((tag) => (
          <Chip
            key={tag.id}
            label={tag.name}
            selected={query[key].includes(tag.id)}
            onToggle={() => set({ [key]: toggle<Id>(query[key], tag.id) })}
          />
        ))}
      </Group>
    ) : null;

  const count = preview.data
    ? preview.data.truncated
      ? t('smart.preview.truncated', { n: preview.data.items.length })
      : tn('smart.preview.count', preview.data.items.length)
    : preview.isError
      ? t('smart.preview.error')
      : t('smart.preview.loading');

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <Field
        label={t('smart.editor.name')}
        value={name}
        onChange={setName}
        error={nameError}
        maxLength={60}
        autoFocus
      />
      {/* the sentence: its opening, then what the work is, how you filed it and what you did with it */}
      <p className="m-0 mt-2 text-lead font-semibold">{t('smart.editor.lead')}</p>
      <div className="flex flex-col gap-4">
        <Group label={t('smart.group.states')}>
          {STATES.map((s) => (
            <Chip
              key={s}
              label={t(`smart.state.${s}` as 'smart.state.unread')}
              selected={query.states.includes(s)}
              onToggle={() => set({ states: toggle(query.states, s) })}
            />
          ))}
        </Group>
        <Group label={t('smart.group.types')}>
          {TYPES.map((type) => (
            <Chip
              key={type}
              label={t(`smart.type.${type}` as 'smart.type.manga')}
              selected={query.content_types.includes(type)}
              onToggle={() => set({ content_types: toggle(query.content_types, type) })}
            />
          ))}
        </Group>
      </div>
      <div className="mt-4 flex flex-col gap-4">
        {tagGroup(t('smart.group.tagsAll'), 'tags_all')}
        {tagGroup(t('smart.group.tagsAny'), 'tags_any')}
        {tagGroup(t('smart.group.tagsNone'), 'tags_none')}
        {choices.collections.length > 0 ? (
          <Group label={t('smart.group.collections')}>
            {choices.collections.map((c) => (
              <Chip
                key={c.id}
                label={c.name}
                selected={query.collections_any.includes(c.id)}
                onToggle={() => set({ collections_any: toggle(query.collections_any, c.id) })}
              />
            ))}
          </Group>
        ) : null}
        <Field
          label={t('smart.editor.text')}
          value={query.text}
          onChange={(text) => set({ text })}
          maxLength={100}
        />
      </div>
      <div className="mt-4 flex flex-col gap-3">
        {tri(t('smart.tri.onShelf'), 'on_shelf')}
        {tri(t('smart.tri.favorite'), 'favorite')}
        {tri(t('smart.tri.hasNote'), 'has_note')}
        {tri(t('smart.tri.hasAnnotations'), 'has_annotations')}
      </div>
      {/* the longest list (every site) comes last, so it does not push the rest out of sight */}
      {choices.sources.length > 0 ? (
        <div className="mt-4">
          <Group label={t('smart.group.sources')}>
            {choices.sources.map((source) => (
              <Chip
                key={source.id}
                label={source.name}
                selected={query.sources.includes(source.id)}
                onToggle={() => set({ sources: toggle(query.sources, source.id) })}
              />
            ))}
          </Group>
        </div>
      ) : null}
      <label className="mt-4 flex flex-wrap items-center justify-between gap-3 text-small font-medium">
        {t('smart.sort.label')}
        <select
          value={query.sort}
          onChange={(event) => set({ sort: event.target.value as SmartSort })}
          className="min-h-11 cursor-pointer rounded-control bg-fill px-3 text-body font-normal text-text hover:bg-fill-strong"
        >
          {SORTS.map((s) => (
            <option key={s} value={s} className="bg-surface text-text">
              {t(`smart.sort.${s}` as 'smart.sort.recent')}
            </option>
          ))}
        </select>
      </label>

      {saveError && !(saveError instanceof ApiError && NAME_ERRORS.has(saveError.code)) ? (
        <ErrorState error={saveError} />
      ) : null}

      {shelf ? (
        <div className="flex flex-col gap-2 border-t border-border pt-4">
          {confirmingDelete ? (
            <>
              <p className="text-body">{t('smart.editor.deleteAsk', { name: shelf.name })}</p>
              <div className="flex gap-2">
                <Button variant="quiet" onClick={() => setConfirmingDelete(false)}>
                  {t('common.cancel')}
                </Button>
                <Button
                  variant="danger"
                  loading={remove.isPending}
                  onClick={() =>
                    remove.mutate(shelf.id, {
                      onSuccess: () => {
                        toast.confirm(t('smart.toast.deleted'));
                        onClose();
                        onDeleted?.();
                      },
                    })
                  }
                >
                  {t('smart.editor.deleteConfirm')}
                </Button>
              </div>
              {remove.isError ? <ErrorState error={remove.error} /> : null}
            </>
          ) : (
            <Button
              variant="quiet"
              className="self-start text-danger"
              onClick={() => setConfirmingDelete(true)}
            >
              {t('smart.editor.delete')}
            </Button>
          )}
        </div>
      ) : null}

      {/* the live count and the actions stay in view while the filters above scroll (plan P5-10) */}
      <div className="sticky bottom-0 -mx-5 -mb-5 flex flex-col gap-3 border-t border-border bg-surface px-5 py-3">
        <p role="status" className="text-body font-medium text-text">
          {count}
        </p>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="quiet" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button variant="primary" type="submit" loading={saving}>
            {t('smart.editor.save')}
          </Button>
        </div>
      </div>
    </form>
  );
}

function Group({ label, children }: { label: string; children: ReactNode }) {
  return (
    <fieldset className="m-0 flex min-w-0 flex-col gap-2 border-0 p-0">
      <legend className="mb-1 p-0 text-small font-medium text-text">{label}</legend>
      <div className="flex flex-wrap gap-2">{children}</div>
    </fieldset>
  );
}
