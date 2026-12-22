import { Check } from 'lucide-react';
import type { ProfileSettings } from '../../api/types';
import { Button } from '../../components/Button';
import { Segmented } from '../../components/Segmented';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import type { StringKey } from '../../i18n/strings';
import { cx } from '../../lib/cx';

type Pages = ProfileSettings['reader_pages'];
type Book = ProfileSettings['reader_book'];
type Common = { open: boolean; onClose: () => void };

const tk = (key: string) => key as StringKey;

export function PagesSettingsSheet({
  open,
  onClose,
  mode,
  direction,
  fit,
  spread,
  onChange,
}: Common & {
  mode: Pages['mode'];
  direction: Pages['direction'];
  fit: Pages['fit'];
  spread: Pages['spread'];
  onChange: (patch: Partial<Pages>) => void;
}) {
  const { t } = useT();
  return (
    <Sheet open={open} onClose={onClose} title={t('reader.settings.title')}>
      <Segmented
        label={t('reader.settings.mode')}
        value={mode}
        onChange={(value) => onChange({ mode: value })}
        options={(['auto', 'paged', 'vertical'] as const).map((value) => ({
          value,
          label: t(tk(`reader.settings.mode.${value === 'vertical' ? 'strip' : value}`)),
        }))}
      />
      <Segmented
        label={t('reader.settings.direction')}
        value={direction}
        onChange={(value) => onChange({ direction: value })}
        options={(['auto', 'rtl', 'ltr'] as const).map((value) => ({
          value,
          label: t(tk(`reader.settings.direction.${value}`)),
        }))}
      />
      <Segmented
        label={t('reader.settings.fit')}
        value={fit}
        onChange={(value) => onChange({ fit: value })}
        options={(['auto', 'width', 'height', 'original'] as const).map((value) => ({
          value,
          label: t(tk(`reader.settings.fit.${value}`)),
        }))}
      />
      <Segmented
        label={t('reader.settings.spread')}
        value={spread}
        onChange={(value) => onChange({ spread: value })}
        options={(['auto', 'single', 'double'] as const).map((value) => ({
          value,
          label: t(tk(`reader.settings.spread.${value}`)),
        }))}
      />
      <p className="text-caption text-text-muted">{t('reader.settings.spread.help')}</p>
      <p className="text-caption text-text-muted">{t('reader.settings.scope')}</p>
      <Button variant="quiet" onClick={onClose}>
        {t('common.close')}
      </Button>
    </Sheet>
  );
}

function RangeField({
  label,
  value,
  min,
  max,
  step,
  onChange,
  format,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
  /** how the value is shown next to the label; default a plain number */
  format?: (value: number) => string;
}) {
  const { formatNumber } = useT();
  return (
    <label className="flex flex-col gap-1">
      <span className="flex items-baseline justify-between text-small text-text-muted">
        {label}
        <bdi dir="ltr" className="tabular-nums">
          {format ? format(value) : formatNumber(Math.round(value * 100) / 100)}
        </bdi>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
        className="h-11 w-full accent-accent"
      />
    </label>
  );
}

export function BookSettingsSheet({
  open,
  onClose,
  book,
  onChange,
}: Common & { book: Book; onChange: (patch: Partial<Book>) => void }) {
  const { t, formatPercent } = useT();
  const themes = ['light', 'sepia', 'dark'] as const;
  return (
    <Sheet open={open} onClose={onClose} title={t('reader.settings.title')}>
      <div className="flex flex-col gap-1">
        <span id="reader-theme-label" className="text-small text-text-muted">
          {t('reader.settings.theme')}
        </span>
        <div role="radiogroup" aria-labelledby="reader-theme-label" className="flex gap-2">
          {themes.map((theme) => {
            const checked = book.theme === theme;
            return (
              // biome-ignore lint/a11y/useSemanticElements: a swatch radiogroup of buttons, same pattern as Segmented
              <button
                key={theme}
                type="button"
                role="radio"
                aria-checked={checked}
                data-reading-theme={theme}
                onClick={() => onChange({ theme })}
                className={cx(
                  'flex min-h-16 flex-1 flex-col items-start justify-between rounded-control bg-reading-bg p-2 text-reading-text',
                  checked ? 'border-2 border-text' : 'border border-border-strong',
                )}
              >
                <span className="flex w-full items-center justify-between">
                  <span className="font-read text-lead">{t('reader.settings.sample')}</span>
                  {checked ? <Check aria-hidden="true" size={20} strokeWidth={1.75} /> : null}
                </span>
                <span className="text-small">{t(tk(`reader.settings.theme.${theme}`))}</span>
              </button>
            );
          })}
        </div>
      </div>
      <Segmented
        label={t('reader.settings.font')}
        value={book.font}
        onChange={(value) => onChange({ font: value })}
        options={[
          { value: 'serif', label: t('reader.settings.font.serif') },
          { value: 'sans', label: t('reader.settings.font.sans') },
        ]}
      />
      <RangeField
        label={t('reader.settings.size')}
        value={book.font_scale}
        min={0.8}
        max={2}
        step={0.1}
        format={formatPercent}
        onChange={(font_scale) => onChange({ font_scale })}
      />
      <RangeField
        label={t('reader.settings.lineHeight')}
        value={book.line_height}
        min={1.2}
        max={2.2}
        step={0.1}
        onChange={(line_height) => onChange({ line_height })}
      />
      {/* only where the screen is wider than the normal column */}
      <div className="hidden lg:block">
        <Segmented
          label={t('reader.settings.measure')}
          value={book.measure}
          onChange={(measure) => onChange({ measure })}
          options={[
            { value: 'normal', label: t('reader.settings.measure.normal') },
            { value: 'wide', label: t('reader.settings.measure.wide') },
          ]}
        />
      </div>
      <Button variant="quiet" onClick={onClose}>
        {t('common.close')}
      </Button>
    </Sheet>
  );
}
