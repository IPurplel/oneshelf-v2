import { useId } from 'react';
import type { ProfileColor } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { AVATARS } from './avatars';

export const COLORS: ProfileColor[] = ['forest', 'olive', 'clay', 'sky', 'plum', 'sand'];
/** The ground of each profile colour (full class names so Tailwind can see them). */
export const SWATCH: Record<ProfileColor, string> = {
  forest: 'bg-profile-forest',
  olive: 'bg-profile-olive',
  clay: 'bg-profile-clay',
  sky: 'bg-profile-sky',
  plum: 'bg-profile-plum',
  sand: 'bg-profile-sand',
};

/** The 24 emoji of avatars.ts, or two letters. `value` is the stored avatar string. */
export function AvatarField({
  value,
  color,
  onChange,
  preview = true,
}: {
  value: string;
  color: ProfileColor;
  onChange: (value: string) => void;
  /** off where the chosen picture is already shown right above the choices */
  preview?: boolean;
}) {
  const { t } = useT();
  const lettersId = useId();
  const isEmoji = AVATARS.includes(value);
  return (
    <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
      <legend className="mb-1 flex items-center gap-3 text-small font-medium">
        {t('profiles.setup.avatar')}
        {preview ? <Avatar profile={{ avatar: value, color }} size="sm" /> : null}
      </legend>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(2.75rem,1fr))] gap-1">
        {AVATARS.map((emoji) => (
          <button
            key={emoji}
            type="button"
            aria-label={t('profiles.setup.avatar.pick', { avatar: emoji })}
            aria-pressed={isEmoji && value === emoji}
            onClick={() => onChange(emoji)}
            className={cx(
              'grid min-h-11 place-items-center rounded-control border text-title-3',
              isEmoji && value === emoji
                ? 'border-text bg-surface-sunk'
                : 'border-transparent hover:bg-surface-sunk',
            )}
          >
            <span aria-hidden="true">{emoji}</span>
          </button>
        ))}
      </div>
      <label htmlFor={lettersId} className="mt-2 text-small font-medium">
        {t('profiles.setup.avatar.letters')}
      </label>
      <input
        id={lettersId}
        value={isEmoji ? '' : value}
        maxLength={2}
        autoComplete="off"
        onChange={(event) => onChange(event.target.value.trim() || (AVATARS[0] ?? ''))}
        className="min-h-11 w-24 rounded-control border border-border-strong bg-surface px-3 text-center"
      />
    </fieldset>
  );
}

export function ColorField({
  value,
  onChange,
}: {
  value: ProfileColor;
  onChange: (value: ProfileColor) => void;
}) {
  const { t } = useT();
  return (
    <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
      <legend className="mb-1 text-small font-medium">{t('profiles.setup.color')}</legend>
      <div role="radiogroup" aria-label={t('profiles.setup.color')} className="flex flex-wrap gap-3">
        {COLORS.map((c) => (
          // biome-ignore lint/a11y/useSemanticElements: colour swatch radio buttons
          <button
            key={c}
            type="button"
            role="radio"
            aria-checked={value === c}
            aria-label={t(`profiles.setup.color.${c}`)}
            onClick={() => onChange(c)}
            className={cx(
              'grid size-11 place-items-center rounded-round border-2',
              value === c ? 'border-text' : 'border-transparent',
            )}
          >
            <span className={cx('size-8 rounded-round', SWATCH[c])} />
          </button>
        ))}
      </div>
    </fieldset>
  );
}
