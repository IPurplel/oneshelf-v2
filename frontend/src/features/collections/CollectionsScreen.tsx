import { useT } from '../../i18n';
import { ShelfSectionNav } from '../organise/ShelfSectionNav';
import { SmartShelvesSection } from '../smart/SmartShelvesSection';

/** P5-0 stub for /shelf/collections (P5-7). Smart shelves are listed here too, by P5-10's section. */
export default function CollectionsScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto flex w-full max-w-300 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('collections.title')}</h1>
      <ShelfSectionNav />
      <SmartShelvesSection />
    </div>
  );
}
