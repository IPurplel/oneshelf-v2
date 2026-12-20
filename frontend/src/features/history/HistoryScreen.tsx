import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';

/** P5-0 stub for /shelf/history (P5-11). */
export default function HistoryScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto flex w-full max-w-180 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('history.title')}</h1>
      <ShelfSectionNav />
    </div>
  );
}
