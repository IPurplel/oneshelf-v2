import { useT } from '../../i18n';

/** E65/E66 inbox. P4-0 stub so the route exists; P4-8 owns this file and replaces the body. */
export default function UpdatesScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto flex w-full max-w-300 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('updates.title')}</h1>
    </div>
  );
}
