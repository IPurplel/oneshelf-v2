import { type FormEvent, useId, useState } from 'react';
import type { Profile, ProfileColor, UiLanguage } from '../../api/types';
import { Button } from '../../components/Button';
import { Segmented } from '../../components/Segmented';
import { useT } from '../../i18n';
import { AVATARS } from '../profiles/avatars';
import { AvatarField, ColorField } from '../profiles/pickers';

export interface ProfileValues {
  name: string;
  avatar: string;
  color: ProfileColor;
  ui_language: UiLanguage;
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
}: Props) {
  const { t } = useT();
  const nameId = useId();
  const [name, setName] = useState(initial?.name ?? '');
  const [avatar, setAvatar] = useState(initial?.avatar ?? AVATARS[0] ?? '');
  const [color, setColor] = useState<ProfileColor>(initial?.color ?? 'forest');
  const [language, setLanguage] = useState<UiLanguage>(initial?.ui_language ?? defaultLanguage);
  const [missing, setMissing] = useState(false);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setMissing(true);
      return;
    }
    onSubmit({ name: name.trim(), avatar, color, ui_language: language });
  };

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
      <div className="flex flex-wrap gap-2">
        <Button type="submit" variant="primary" loading={loading}>
          {submitLabel}
        </Button>
        {onCancel ? (
          <Button variant="quiet" onClick={onCancel}>
            {t('common.cancel')}
          </Button>
        ) : null}
      </div>
    </form>
  );
}
