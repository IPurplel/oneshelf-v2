import { type FormEvent, type KeyboardEvent, useId, useRef, useState } from 'react';
import type { Profile, ProfileColor, UiLanguage } from '../../api/types';
import { Avatar } from '../../components/Avatar';
import { Button } from '../../components/Button';
import { Field } from '../../components/Field';
import { Segmented } from '../../components/Segmented';
import { Sheet } from '../../components/Sheet';
import { useT } from '../../i18n';
import { cx } from '../../lib/cx';
import { passwordProblem, usernameProblem } from '../profiles/accounts';
import { AVATARS } from '../profiles/avatars';
import { AvatarField, COLORS, ColorField } from '../profiles/pickers';
import { SettingGroup, SettingRow } from './SettingRow';
import { Switch } from './Switch';

export interface ProfileValues {
  name: string;
  avatar: string;
  color: ProfileColor;
  ui_language: UiLanguage;
  /** only with `account`: a new person's way in */
  username?: string;
  password?: string;
  can_add_people?: boolean;
}

interface Props {
  initial?: Profile | undefined;
  submitLabel: string;
  loading?: boolean;
  onSubmit: (values: ProfileValues) => void;
  /** a server problem such as a taken name, shown by the caller beside the button */
  extra?: React.ReactNode;
  onCancel?: () => void;
  defaultLanguage: UiLanguage;
  /** a new person while accounts are on also gets a username and a first password; the owner may let them add family */
  account?: { canGrant: boolean } | undefined;
  /** stacked: the setup / dialog look. settings: SettingGroup rows with the avatar in a sheet (My profile). */
  variant?: 'stacked' | 'settings';
  /** the submit button shows its inline success state (check + "Saved") while true */
  saved?: boolean;
}

const SWATCH: Record<ProfileColor, string> = {
  forest: 'bg-profile-forest',
  olive: 'bg-profile-olive',
  clay: 'bg-profile-clay',
  sky: 'bg-profile-sky',
  plum: 'bg-profile-plum',
  sand: 'bg-profile-sand',
};

/** Colour radiogroup with a roving tab stop; arrows follow the UI direction. */
function ColorSwatches({
  value,
  onChange,
  labelId,
}: {
  value: ProfileColor;
  onChange: (value: ProfileColor) => void;
  labelId: string;
}) {
  const { t, dir } = useT();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKeyDown = (event: KeyboardEvent, index: number) => {
    const sign = dir === 'rtl' ? -1 : 1;
    const step =
      event.key === 'ArrowRight'
        ? sign
        : event.key === 'ArrowLeft'
          ? -sign
          : event.key === 'ArrowDown'
            ? 1
            : event.key === 'ArrowUp'
              ? -1
              : 0;
    if (!step) return;
    event.preventDefault();
    const next = (index + step + COLORS.length) % COLORS.length;
    const color = COLORS[next];
    if (!color) return;
    onChange(color);
    refs.current[next]?.focus();
  };
  return (
    <div role="radiogroup" aria-labelledby={labelId} className="flex flex-wrap gap-1">
      {COLORS.map((c, index) => (
        // biome-ignore lint/a11y/useSemanticElements: colour swatch radio buttons
        <button
          key={c}
          ref={(el) => {
            refs.current[index] = el;
          }}
          type="button"
          role="radio"
          aria-checked={value === c}
          aria-label={t(`profiles.setup.color.${c}`)}
          tabIndex={value === c ? 0 : -1}
          onClick={() => onChange(c)}
          onKeyDown={(event) => onKeyDown(event, index)}
          className={cx(
            'grid size-11 place-items-center rounded-round border-2',
            value === c ? 'border-text' : 'border-transparent',
          )}
        >
          <span className={cx('size-8 rounded-round', SWATCH[c])} />
        </button>
      ))}
    </div>
  );
}

/** Name, avatar, colour, language: the "My profile" form and the owner's add/edit dialog share it. */
export function ProfileForm({
  initial,
  submitLabel,
  loading,
  onSubmit,
  extra,
  onCancel,
  defaultLanguage,
  account,
  variant = 'stacked',
  saved = false,
}: Props) {
  const { t } = useT();
  const nameId = useId();
  const colorLabelId = useId();
  const languageLabelId = useId();
  const [avatarOpen, setAvatarOpen] = useState(false);
  const [name, setName] = useState(initial?.name ?? '');
  const [avatar, setAvatar] = useState(initial?.avatar ?? AVATARS[0] ?? '');
  const [color, setColor] = useState<ProfileColor>(initial?.color ?? 'forest');
  const [language, setLanguage] = useState<UiLanguage>(initial?.ui_language ?? defaultLanguage);
  const [missing, setMissing] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [canAdd, setCanAdd] = useState(false);
  const [checked, setChecked] = useState(false);
  const nameProblem = usernameProblem(username);
  const secretProblem = passwordProblem(password);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setMissing(true);
      return;
    }
    const values: ProfileValues = { name: name.trim(), avatar, color, ui_language: language };
    if (account) {
      setChecked(true);
      if (nameProblem || secretProblem) return;
      values.username = username.trim();
      values.password = password;
      if (canAdd) values.can_add_people = true;
    }
    onSubmit(values);
  };

  const buttons = (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        type="submit"
        variant="primary"
        loading={loading}
        success={saved}
        successLabel={t('settings.saved')}
      >
        {submitLabel}
      </Button>
      {onCancel ? (
        <Button variant="quiet" onClick={onCancel}>
          {t('common.cancel')}
        </Button>
      ) : null}
    </div>
  );

  if (variant === 'settings') {
    return (
      <form onSubmit={submit} noValidate className="flex flex-col gap-5">
        <SettingGroup title={t('settingsProfile.group.identity')}>
          <div className="py-3">
            <Field
              label={t('profiles.setup.name')}
              value={name}
              maxLength={40}
              error={missing && !name.trim() ? t('profiles.setup.name.required') : null}
              onChange={(v) => {
                setName(v);
                setMissing(false);
              }}
            />
          </div>
          <SettingRow label={t('profiles.setup.avatar')}>
            <div className="flex items-center gap-3">
              <Avatar profile={{ avatar, color }} size="md" />
              <Button variant="secondary" onClick={() => setAvatarOpen(true)}>
                {t('settingsProfile.avatar.change')}
              </Button>
            </div>
          </SettingRow>
          <SettingRow label={t('profiles.setup.color')} labelId={colorLabelId}>
            <ColorSwatches value={color} onChange={setColor} labelId={colorLabelId} />
          </SettingRow>
          <SettingRow
            label={t('profiles.setup.language')}
            labelId={languageLabelId}
            description={t('settingsProfile.language.hint')}
          >
            <Segmented<UiLanguage>
              label={t('profiles.setup.language')}
              className="[&>span:first-child]:sr-only"
              value={language}
              onChange={setLanguage}
              options={[
                { value: 'ar', label: 'العربية' },
                { value: 'en', label: 'English' },
              ]}
            />
          </SettingRow>
        </SettingGroup>
        {extra}
        {buttons}
        <Sheet
          open={avatarOpen}
          onClose={() => setAvatarOpen(false)}
          title={t('settingsProfile.avatar.sheetTitle')}
        >
          <AvatarField value={avatar} color={color} onChange={setAvatar} />
          <Button variant="primary" className="w-fit" onClick={() => setAvatarOpen(false)}>
            {t('settingsProfile.avatar.done')}
          </Button>
        </Sheet>
      </form>
    );
  }

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-5">
      <div className="flex flex-col gap-2">
        <label htmlFor={nameId} className="text-small font-medium">
          {t('profiles.setup.name')}
        </label>
        <input
          id={nameId}
          value={name}
          maxLength={40}
          autoComplete="off"
          aria-invalid={missing && !name.trim() ? true : undefined}
          onChange={(event) => {
            setName(event.target.value);
            setMissing(false);
          }}
          className="min-h-11 rounded-control border border-border-strong bg-surface-sunk px-3"
        />
        {missing && !name.trim() ? (
          <p role="alert" className="text-small text-danger">
            {t('profiles.setup.name.required')}
          </p>
        ) : null}
      </div>
      {account ? (
        <>
          <Field
            label={t('accounts.username')}
            value={username}
            onChange={setUsername}
            error={checked && nameProblem ? t(nameProblem) : null}
            hint={t('accounts.usernameHint')}
            autoComplete="off"
            plain
            maxLength={30}
          />
          <Field
            label={t('accounts.people.firstPassword')}
            value={password}
            onChange={setPassword}
            error={checked && secretProblem ? t(secretProblem) : null}
            hint={t('accounts.people.firstPasswordHint')}
            password
            autoComplete="new-password"
            maxLength={128}
          />
          {account.canGrant ? (
            <Switch
              label={t('accounts.people.canAdd')}
              description={t('accounts.people.canAddHint')}
              checked={canAdd}
              onChange={setCanAdd}
            />
          ) : null}
        </>
      ) : null}
      <AvatarField value={avatar} color={color} onChange={setAvatar} />
      <ColorField value={color} onChange={setColor} />
      <Segmented<UiLanguage>
        label={t('profiles.setup.language')}
        value={language}
        onChange={setLanguage}
        options={[
          { value: 'ar', label: 'العربية' },
          { value: 'en', label: 'English' },
        ]}
      />
      {extra}
      {buttons}
    </form>
  );
}
