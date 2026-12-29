import { Segmented } from '../../components/Segmented';
import { useT } from '../../i18n';
import { type ThemeChoice, useTheme } from '../../lib/theme';

/** Settings › Appearance (this device; stored in this browser, not on the profile). Package U-2 owns this file. */
export function AppearanceSection() {
  const { t } = useT();
  const { theme, setTheme } = useTheme();
  // the page's heading already names it: the control and the one thing to know about it
  return (
    <div className="flex flex-col gap-3">
      <Segmented<ThemeChoice>
        label={t('settings.profile.theme')}
        hideLabel
        value={theme}
        onChange={setTheme}
        options={[
          { value: 'system', label: t('settings.profile.theme.system') },
          { value: 'light', label: t('settings.profile.theme.light') },
          { value: 'dark', label: t('settings.profile.theme.dark') },
        ]}
      />
      <p className="text-small text-text-muted">{t('settingsProfile.theme.hint')}</p>
    </div>
  );
}
