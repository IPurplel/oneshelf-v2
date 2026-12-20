import { useT } from '../../i18n';

/** P5-0 stub for /works/:workId/annotations (P5-9). */
export default function WorkAnnotationsScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto flex w-full max-w-180 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('annotations.title')}</h1>
    </div>
  );
}
