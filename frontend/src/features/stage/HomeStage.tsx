import type { SourceInfo } from '../../api/types';
import { useT } from '../../i18n';
import { BookStage } from './BookStage';
import { useHomePicks } from './useHomePicks';

/** Home's stage on a desktop (PicksStage is the phone and tablet one). */
export function HomeStage({ sources, ready }: { sources: SourceInfo[]; ready: boolean }) {
  const { t } = useT();
  const { items, pending } = useHomePicks(sources, ready);
  return (
    <BookStage
      heading={t('stage.home')}
      items={items}
      pending={pending}
      sourceName={(id) => sources.find((s) => s.id === id)?.name ?? ''}
    />
  );
}
