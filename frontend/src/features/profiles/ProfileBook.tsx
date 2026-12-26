import type { Profile } from '../../api/types';
import { cx } from '../../lib/cx';

const COLOR: Record<Profile['color'], string> = {
  forest: 'bg-profile-forest',
  olive: 'bg-profile-olive',
  clay: 'bg-profile-clay',
  sky: 'bg-profile-sky',
  plum: 'bg-profile-plum',
  sand: 'bg-profile-sand',
};

/** A person as a book (DESIGN §7 Profile picker): their colour is the binding, the line beside the spine its hinge,
 * the avatar the device on the front, the name printed under a rule in the reading face. */
export function ProfileBook({
  profile,
  name,
  className,
}: {
  profile: Pick<Profile, 'avatar' | 'color'>;
  name: string;
  className?: string;
}) {
  return (
    <span
      className={cx(
        'relative flex aspect-[2/3] w-full flex-col items-center rounded-cover px-2 pb-3 text-on-profile',
        COLOR[profile.color],
        className,
      )}
    >
      <span aria-hidden="true" className="absolute inset-y-0 start-2 w-px bg-on-profile/30" />
      <span aria-hidden="true" className="flex flex-1 select-none items-center font-read text-display">
        {profile.avatar}
      </span>
      <span className="flex min-h-14 w-full items-center justify-center border-t border-on-profile/40 pt-2">
        <span className="line-clamp-2 break-words text-center font-read text-body font-semibold max-[22rem]:text-small">
          <bdi>{name}</bdi>
        </span>
      </span>
    </span>
  );
}

/** The board a book stands on; it runs the whole width of whatever clips it, so neighbours share one board. */
export function Board() {
  return (
    <span aria-hidden="true" className="os-plank w-full">
      <span className="absolute inset-y-0 -inset-x-[100vw] bg-plank" />
    </span>
  );
}
