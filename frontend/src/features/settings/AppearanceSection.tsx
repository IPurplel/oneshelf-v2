import { Segmented } from '../../components/Segmented';
import { useT } from '../../i18n';
import { type ThemeChoice, useTheme } from '../../lib/theme';

/** Settings › Appearance (this device; stored in this browser, not on the profile). Package U-2 owns this file. */
export function AppearanceSection() {
  const { t } = useT();
  const { theme, setTheme } = useTheme();
  return (
    <Segmented<ThemeChoice>
      label={t('settings.profile.theme')}
      value={theme}
      onChange={setTheme}
      options={[
        { value: 'system', label: t('settings.profile.theme.system') },
        { value: 'light', label: t('settings.profile.theme.light') },
        { value: 'dark', label: t('settings.profile.theme.dark') },
      ]}
    />
  );
}
