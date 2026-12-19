import { LoaderCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useT } from '../i18n';
import { cx } from '../lib/cx';

interface SpinnerProps {
  /** accessible name; defaults to the translated "Loading" */
  label?: string;
  /** nothing is shown before this (DESIGN §9: under 400 ms show nothing new) */
  delayMs?: number;
  /** inside a control that already carries aria-busy */
  decorative?: boolean;
  className?: string;
}

export function Spinner({ label, delayMs = 400, decorative = false, className }: SpinnerProps) {
  const { t } = useT();
  const [visible, setVisible] = useState(delayMs <= 0);
  useEffect(() => {
    if (delayMs <= 0) return;
    const id = setTimeout(() => setVisible(true), delayMs);
    return () => clearTimeout(id);
  }, [delayMs]);
  if (!visible) return null;
  const icon = (
    <LoaderCircle aria-hidden="true" size={20} strokeWidth={1.75} className="motion-safe:animate-spin" />
  );
  if (decorative) return <span className={cx('inline-flex', className)}>{icon}</span>;
  return (
    <span role="status" className={cx('inline-flex items-center gap-2 text-text-muted', className)}>
      {icon}
      <span className="sr-only">{label ?? t('common.loading')}</span>
    </span>
  );
}
