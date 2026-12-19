import { EmptyState } from '../../components/EmptyState';
import { useT } from '../../i18n';

// P3-7 replaces this stub with the real list (jobs, progress, pause, retry); the route and strings are fixed here.
export default function DownloadsScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto flex w-full max-w-300 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('downloads.title')}</h1>
      <EmptyState title={t('downloads.empty')} />
    </div>
  );
}
