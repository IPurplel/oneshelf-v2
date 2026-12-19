import type { HTMLAttributes } from 'react';
import type { Profile } from '../api/types';
import { cx } from '../lib/cx';

type AvatarSize = 'sm' | 'md' | 'lg';
interface AvatarProps extends HTMLAttributes<HTMLSpanElement> {
  profile: Pick<Profile, 'avatar' | 'color'>;
  /** sm 32 px, md 56 px (picker rows), lg 96 px (desktop picker) */
  size: AvatarSize;
}

// Full class names so Tailwind can see them.
const COLOR = {
  forest: 'bg-profile-forest',
  olive: 'bg-profile-olive',
  clay: 'bg-profile-clay',
  sky: 'bg-profile-sky',
  plum: 'bg-profile-plum',
  sand: 'bg-profile-sand',
} as const;
const SIZE: Record<AvatarSize, string> = {
  sm: 'size-8 text-small',
  md: 'size-14 text-title-3',
  lg: 'size-24 text-title-1',
};

/** Decorative: the profile's name is always printed next to it. The avatar string is the user's own emoji or two letters. */
export function Avatar({ profile, size, className, ...rest }: AvatarProps) {
  return (
    <span
      aria-hidden="true"
      className={cx(
        'inline-flex shrink-0 select-none items-center justify-center rounded-round font-medium text-on-profile',
        COLOR[profile.color],
        SIZE[size],
        className,
      )}
      {...rest}
    >
      {profile.avatar}
    </span>
  );
}
