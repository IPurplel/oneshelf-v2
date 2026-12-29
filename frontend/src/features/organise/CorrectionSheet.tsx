import { useState } from 'react';
import type { CorrectableType, Direction, WorkCorrection } from '../../api/types';
import { Button } from '../../components/Button';
import { ErrorState } from '../../components/ErrorState';
import { Field } from '../../components/Field';
import { Segmented } from '../../components/Segmented';
import { Sheet } from '../../components/Sheet';
import { Skeleton } from '../../components/Skeleton';
import { useT } from '../../i18n';
import type { StringKey } from '../../i18n/strings';
import { Pending } from '../shelf/Pending';
import { useCorrection, useCorrectionActions } from './hooks';

const TYPES: CorrectableType[] = ['manga', 'manhwa', 'manhua', 'comic', 'book', 'novel', 'paper', 'other'];
type DirectionChoice = 'source' | Direction;
const DIRECTIONS: DirectionChoice[] = ['source', 'rtl', 'ltr', 'vertical'];

/** Per-profile corrections of title, type and direction (E96). The source's own values stay untouched (INV-4). */
export function CorrectionSheet({
  workId,
  open,
  onClose,
}: {
  workId: string;
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useT();
  const query = useCorrection(workId, open);
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={t('organise.correct.title')}
      description={t('organise.correct.description')}
    >
      {query.isPending ? (
        <Pending>
          <Skeleton className="h-40 w-full" />
        </Pending>
      ) : null}
      {query.isError ? <ErrorState error={query.error} onRetry={() => query.refetch()} /> : null}
      {query.isSuccess ? (
        <CorrectionForm
          key={query.data.updated_at ?? 'none'}
          data={query.data}
          workId={workId}
          onClose={onClose}
        />
      ) : null}
    </Sheet>
  );
}

function CorrectionForm({
  data,
  workId,
  onClose,
}: {
  data: WorkCorrection;
  workId: string;
  onClose: () => void;
}) {
  const { t } = useT();
  const { save, reset } = useCorrectionActions(workId);
  const [title, setTitle] = useState(data.title ?? '');
  const [type, setType] = useState<CorrectableType | ''>(data.content_type ?? '');
  const [direction, setDirection] = useState<DirectionChoice>(data.reading_direction ?? 'source');

  const trimmed = title.trim();
  const empty = !trimmed && !type && direction === 'source';
  const error = save.error ?? reset.error;

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        if (empty) return;
        save.mutate(
          {
            title: trimmed || null,
            content_type: type || null,
            reading_direction: direction === 'source' ? null : direction,
          },
          { onSuccess: onClose },
        );
      }}
    >
      <Field
        label={t('organise.correct.titleField')}
        hint={t('organise.correct.sourceTitle', { title: data.source_title })}
        value={title}
        onChange={setTitle}
        maxLength={300}
      />
      <div className="flex flex-col gap-1">
        <label htmlFor="correction-type" className="text-small font-medium">
          {t('organise.correct.type')}
        </label>
        <select
          id="correction-type"
          value={type}
          onChange={(e) => setType(e.target.value as CorrectableType | '')}
          className="min-h-11 w-full rounded-control border border-border-strong bg-surface-sunk px-3 text-body text-text"
        >
          <option value="">{t('organise.correct.type.source')}</option>
          {TYPES.map((v) => (
            <option key={v} value={v}>
              {t(`organise.correct.type.${v}` as StringKey)}
            </option>
          ))}
        </select>
      </div>
      <Segmented
        label={t('organise.correct.direction')}
        value={direction}
        onChange={setDirection}
        // two rows of two: four labels do not fit one row of a phone
        className="[&_[role=radiogroup]]:grid [&_[role=radiogroup]]:w-full [&_[role=radiogroup]]:grid-cols-2"
        options={DIRECTIONS.map((v) => ({
          value: v,
          label: t(`organise.correct.direction.${v}` as StringKey),
        }))}
      />
      {empty ? <p className="text-small text-text-muted">{t('organise.correct.empty')}</p> : null}
      {error ? <ErrorState error={error} /> : null}
      <div className="flex flex-col gap-2">
        <Button
          type="submit"
          variant={empty ? 'secondary' : 'primary'}
          loading={save.isPending}
          disabled={empty}
        >
          {t('common.save')}
        </Button>
        {data.updated_at ? (
          <Button
            variant="quiet"
            loading={reset.isPending}
            onClick={() => reset.mutate(undefined, { onSuccess: onClose })}
          >
            {t('organise.correct.reset')}
          </Button>
        ) : null}
        <Button variant="quiet" onClick={onClose}>
          {t('common.cancel')}
        </Button>
      </div>
    </form>
  );
}
