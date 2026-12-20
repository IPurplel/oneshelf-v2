import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';

/** P5-0 stub for /shelf/collections/:collectionId (P5-7). */
export default function CollectionScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto flex w-full max-w-300 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('collections.title')}</h1>
      <ShelfSectionNav />
    </div>
  );
}
