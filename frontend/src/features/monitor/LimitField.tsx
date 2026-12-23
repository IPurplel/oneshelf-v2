import { Field } from '../../components/Field';
import { useT } from '../../i18n';
import { parseLimit } from './limits';

/** A whole number. With `fallback` it may be empty, which means the general limit. */
export function LimitField({
  label,
  value,
  onChange,
  fallback,
  checked,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  fallback?: string;
  /** show what is wrong only after a try to save */
  checked: boolean;
}) {
  const { t } = useT();
  const parsed = parseLimit(value);
  const wrong = parsed === undefined || (parsed === null && fallback === undefined);
  return (
    <Field
      label={label}
      value={value}
      onChange={onChange}
      inputMode="numeric"
      maxLength={7}
      autoComplete="off"
      error={checked && wrong ? t('monitor.limit.invalid') : null}
      hint={fallback === undefined ? undefined : t('monitor.limit.default', { n: fallback })}
    />
  );
}
