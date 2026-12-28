import { AArrowDown, AArrowUp, Check, type LucideIcon, Minus, Plus } from 'lucide-react';
import { useId } from 'react';
import type { ProfileSettings } from '../../api/types';
import { IconButton } from '../../components/IconButton';
import { Segmented } from '../../components/Segmented';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import type { StringKey } from '../../i18n/strings';
import { cx } from '../../lib/cx';
import { readingType } from './epubCss';

type Pages = ProfileSettings['reader_pages'];
type Book = ProfileSettings['reader_book'];
type Common = { open: boolean; onClose: () => void };

const tk = (key: string) => key as StringKey;

export function PagesSettingsSheet({
  open,
  onClose,
  mode,
  strip = false,
  direction,
  fit,
  spread,
  onChange,
}: Common & {
  mode: Pages['mode'];
  /** what is on screen now: a long strip has no direction and no pages side by side */
  strip?: boolean;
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
      {strip ? null : (
        <Segmented
          label={t('reader.settings.direction')}
          value={direction}
          onChange={(value) => onChange({ direction: value })}
          options={(['auto', 'rtl', 'ltr'] as const).map((value) => ({
            value,
            label: t(tk(`reader.settings.direction.${value}`)),
          }))}
        />
      )}
      <Segmented
        label={t('reader.settings.fit')}
        // four choices have to share the width of a phone, in either language, each on one line
        className="[&_[role=radio]]:px-2 sm:[&_[role=radio]]:px-3"
        value={fit}
        onChange={(value) => onChange({ fit: value })}
        options={(['auto', 'width', 'height', 'original'] as const).map((value) => ({
          value,
          label: t(tk(`reader.settings.fit.${value}`)),
        }))}
      />
      {strip ? null : (
        <div className="flex flex-col gap-2">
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
        </div>
      )}
      <p className="text-caption text-text-muted">{t('reader.settings.scope')}</p>
    </Sheet>
  );
}

/** A slider with a button at each end that moves it one step, and its value beside its name. */
function Stepper({
  label,
  value,
  min,
  max,
  step,
  onChange,
  format,
  less,
  more,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
  /** how the value is shown next to the label; default a plain number */
  format?: (value: number) => string;
  less: { label: string; icon: LucideIcon };
  more: { label: string; icon: LucideIcon };
}) {
  const { formatNumber } = useT();
  const inputId = useId();
  const move = (by: number) =>
    onChange(Math.round(Math.min(max, Math.max(min, value + by * step)) * 100) / 100);
  return (
    // the label's line runs the whole width; under it the slider between its two buttons, which lean into the sheet's
    // padding so that their glyphs keep to its edge
    <div className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-1 gap-y-1">
      <IconButton
        label={less.label}
        icon={less.icon}
        disabled={value <= min}
        onClick={() => move(-1)}
        className="-ms-3 row-start-2"
      />
      <label htmlFor={inputId} className="contents">
        <span className="col-span-3 col-start-1 row-start-1 flex items-baseline justify-between text-small font-medium">
          {label}
          <bdi dir="ltr" className="text-text-muted tabular-nums">
            {format ? format(value) : formatNumber(Math.round(value * 100) / 100)}
          </bdi>
        </span>
        <input
          id={inputId}
          type="range"
          min={min}
          max={max}
          step={step}
          value={value}
          onChange={(event) => onChange(Number(event.target.value))}
          className="col-start-2 row-start-2 h-11 w-full accent-accent"
        />
      </label>
      <IconButton
        label={more.label}
        icon={more.icon}
        tipAtEnd
        disabled={value >= max}
        onClick={() => move(1)}
        className="-me-3 row-start-2"
      />
    </div>
  );
}

export function BookSettingsSheet({
  open,
  onClose,
  book,
  rtl,
  onChange,
}: Common & {
  book: Book;
  /** an Arabic book: its sample is in Arabic and set as its pages are */
  rtl?: boolean;
  onChange: (patch: Partial<Book>) => void;
}) {
  const { t, lang, formatPercent } = useT();
  const themes = ['light', 'sepia', 'dark'] as const;
  const arabic = rtl ?? lang === 'ar';
  const type = readingType(book.font_scale, book.line_height, arabic);
  const face = book.font === 'serif' ? 'font-read' : 'font-ui';
  return (
    <Sheet open={open} onClose={onClose} title={t('reader.settings.title')}>
      {/* the page as it will look: every choice below shows here at once */}
      <figure
        aria-label={t('reader.settings.preview')}
        data-reading-theme={book.theme}
        className="m-0 h-32 shrink-0 overflow-hidden rounded-control border border-border bg-reading-bg px-4 py-3 text-reading-text"
      >
        <p
          dir={arabic ? 'rtl' : 'ltr'}
          lang={arabic ? 'ar' : 'en'}
          className={face}
          style={{ fontSize: `${type.size}px`, lineHeight: type.line }}
        >
          {t(arabic ? 'reader.settings.preview.ar' : 'reader.settings.preview.latin')}
        </p>
      </figure>
      <Stepper
        label={t('reader.settings.size')}
        value={book.font_scale}
        min={0.8}
        max={2}
        step={0.1}
        format={formatPercent}
        less={{ label: t('reader.settings.size.smaller'), icon: AArrowDown }}
        more={{ label: t('reader.settings.size.bigger'), icon: AArrowUp }}
        onChange={(font_scale) => onChange({ font_scale })}
      />
      <div className="flex flex-col gap-1">
        <span id="reader-theme-label" className="text-small font-medium">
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
                  'flex min-h-18 flex-1 flex-col items-center justify-center gap-1 rounded-control border-2 bg-reading-bg p-2 text-reading-text',
                  checked ? 'border-text' : 'border-border',
                )}
              >
                <span aria-hidden="true" className="font-read text-title-2">
                  {t('reader.settings.sample')}
                </span>
                <span className="flex items-center gap-1 text-small">
                  {checked ? <Check aria-hidden="true" size={16} strokeWidth={1.75} /> : null}
                  {t(tk(`reader.settings.theme.${theme}`))}
                </span>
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
      <Stepper
        label={t('reader.settings.lineHeight')}
        value={book.line_height}
        min={1.2}
        max={2.2}
        step={0.1}
        less={{ label: t('reader.settings.lineHeight.less'), icon: Minus }}
        more={{ label: t('reader.settings.lineHeight.more'), icon: Plus }}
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
    </Sheet>
  );
}
