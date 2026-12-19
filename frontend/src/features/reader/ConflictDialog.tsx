import { useRef } from 'react';
import type { Progress } from '../../api/types';
import { Button } from '../../components/Button';
import { Dialog } from '../../components/Dialog';
import { useT } from '../../i18n';
import type { StringKey } from '../../i18n/strings';

interface ConflictDialogProps {
  server: Progress | null;
  onGo: () => void;
  onStay: () => void;
}

const KNOWN_DEVICES = ['Phone', 'Tablet', 'Desktop'] as const;

/** "You reached {where} on {device} {time}": a different position from another device. The reader chooses;
 * Esc does not (LIB-UX-004: never overwrite a newer position without confirmation). */
export function ConflictDialog({ server, onGo, onStay }: ConflictDialogProps) {
  const { t, formatNumber, formatPercent, formatDate } = useT();
  const goRef = useRef<HTMLButtonElement>(null);
  let description = '';
  if (server) {
    const locator = server.locator;
    const where =
      locator?.type === 'epub'
        ? t('reader.conflict.where.chapter', {
            n: formatNumber(locator.spine_index + 1),
            percent: formatPercent(locator.progression),
          })
        : t('reader.conflict.where.page', {
            n: formatNumber((locator?.type === 'pages' ? locator.page_index : 0) + 1),
          });
    const label = server.client_label;
    const known = KNOWN_DEVICES.find((d) => d === label);
    const device = known
      ? t(`reader.conflict.device.${known}` as StringKey)
      : t('reader.conflict.device.unknown');
    const time = server.updated_at ? formatDate(server.updated_at, 'relative') : '';
    description = t('reader.conflict', { where, device, time }).replace(/\s+\./, '.');
  }
  return (
    <Dialog
      open={server !== null}
      onClose={() => {}}
      title={t('reader.conflict.title')}
      description={description}
      initialFocus={goRef}
    >
      <div className="flex flex-col gap-2 sm:flex-row">
        <Button ref={goRef} variant="primary" onClick={onGo}>
          {t('reader.conflict.go')}
        </Button>
        <Button variant="secondary" onClick={onStay}>
          {t('reader.conflict.stay')}
        </Button>
      </div>
    </Dialog>
  );
}
