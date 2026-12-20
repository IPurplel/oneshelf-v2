import { useT } from '../../i18n';

/** E60 list of the profile's follows. P4-0 stub so the route exists; P4-9 owns this file and replaces the body. */
export default function FollowingScreen() {
  const { t } = useT();
  return (
    <div className="mx-auto flex w-full max-w-300 flex-col gap-5 px-4 py-6 md:px-5 lg:px-6 lg:py-7">
      <h1 className="text-title-2 font-semibold">{t('following.title')}</h1>
    </div>
  );
}
