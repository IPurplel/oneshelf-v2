import { AArrowDown, AArrowUp, Check, type LucideIcon, Minus, Plus } from 'lucide-react';
import { type ReactNode, useId } from 'react';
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

/** Choices with a picture of what each does: native radios, so arrows and focus come with them. */
function PictureChoice<V extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: V;
  options: { value: V; label: string; picture: ReactNode }[];
  onChange: (value: V) => void;
}) {
  const labelId = useId();
  const name = useId();
  return (
    <div className="flex flex-col gap-1">
      <span id={labelId} className="text-small font-medium">
        {label}
      </span>
      <div role="radiogroup" aria-labelledby={labelId} className="grid grid-cols-3 gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className="flex cursor-pointer flex-col items-center gap-2 rounded-control border-2 border-transparent bg-fill p-2 text-center text-small has-checked:border-text has-checked:font-medium has-focus-visible:outline-(length:--focus-width) has-focus-visible:outline-offset-2 has-focus-visible:outline-focus"
          >
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={option.value === value}
              onChange={() => onChange(option.value)}
              className="sr-only"
            />
            <span aria-hidden="true" className="flex h-12 items-center justify-center gap-1">
              {option.picture}
            </span>
            {option.label}
          </label>
        ))}
      </div>
    </div>
  );
}

/** a page in a diagram: a sheet with a bit of its panels */
function MiniPage({ className }: { className?: string }) {
  return (
    <span className={cx('flex h-11 w-8 flex-col gap-0.5 rounded-cover bg-surface p-1', className)}>
      <span className="h-3 bg-text-muted" />
      <span className="flex flex-1 gap-0.5">
        <span className="flex-1 bg-border-strong" />
        <span className="flex-1 bg-border-strong" />
      </span>
    </span>
  );
}

const MODE_PICTURE = {
  auto: (
    <>
      <MiniPage />
      <span className="flex h-12 w-4 flex-col rounded-cover bg-surface px-0.5">
        <span className="h-4 bg-text-muted" />
        <span className="h-4 bg-border-strong" />
        <span className="flex-1 bg-text-muted" />
      </span>
    </>
  ),
  paged: (
    <>
      <MiniPage className="opacity-50" />
      <MiniPage />
    </>
  ),
  vertical: (
    <span className="flex h-12 w-8 flex-col overflow-hidden rounded-cover bg-surface px-1">
      <span className="h-4 shrink-0 bg-text-muted" />
      <span className="h-5 shrink-0 bg-border-strong" />
      <span className="h-4 shrink-0 bg-text-muted" />
    </span>
  ),
} as const;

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
      <PictureChoice
        label={t('reader.settings.mode')}
        value={mode}
        onChange={(value) => onChange({ mode: value })}
        options={(['auto', 'paged', 'vertical'] as const).map((value) => ({
          value,
          label: t(tk(`reader.settings.mode.${value === 'vertical' ? 'strip' : value}`)),
          picture: MODE_PICTURE[value],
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
        // four choices have to fit a 320 px phone
        className="[&_[role=radio]]:px-3 max-[23rem]:[&_[role=radio]]:px-2"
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
    <div className="flex items-end gap-2">
      <IconButton label={less.label} icon={less.icon} disabled={value <= min} onClick={() => move(-1)} />
      <label htmlFor={inputId} className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="flex items-baseline justify-between text-small font-medium">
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
          className="h-11 w-full accent-accent"
        />
      </label>
      <IconButton
        label={more.label}
        icon={more.icon}
        tipAtEnd
        disabled={value >= max}
        onClick={() => move(1)}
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
                  'flex min-h-20 flex-1 flex-col items-center justify-center gap-1 rounded-control border-2 bg-reading-bg p-2 text-reading-text',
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
