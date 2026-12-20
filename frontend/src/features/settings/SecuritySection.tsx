import { ChangePinSection } from './ChangePinSection';
import { SettingGroup } from './SettingRow';

/** Settings › Security (owner): the owner PIN row. */
export function SecuritySection() {
  return (
    <SettingGroup>
      <ChangePinSection />
    </SettingGroup>
  );
}
