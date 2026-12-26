import {
  Activity,
  BookOpen,
  Download,
  HardDrive,
  Library,
  type LucideIcon,
  Palette,
  Rss,
  Shield,
  Upload,
  User,
  Users,
} from 'lucide-react';
import { createElement, Fragment, type ReactNode } from 'react';
import type { Profile } from '../../api/types';
import type { StringKey } from '../../i18n/strings';
import { AppearanceSection } from './AppearanceSection';
import { BackupSection } from './BackupSection';
import { ImportSection } from './ImportSection';
import { ProfileSection } from './ProfileSection';
import { ProfilesSection } from './ProfilesSection';
import { ReadingSettings } from './ReadingSettings';
import { SecuritySection } from './SecuritySection';
import { SourcesSection } from './SourcesSection';
import { StorageSection } from './StorageSection';

export type SectionId =
  'profile' | 'appearance' | 'reading' | 'profiles' | 'security' | 'sources' | 'storage' | 'import';
export type GroupId = 'you' | 'household' | 'server';

export interface SettingsSection {
  id: SectionId;
  group: GroupId;
  icon: LucideIcon;
  titleKey: StringKey;
  /** hidden from members (the `sources` section is shown read-only to a member when a source has a choice) */
  ownerOnly: boolean;
  /** also for someone the owner lets add their own family (ARCHITECTURE §4.6) */
  peopleManagers?: boolean;
  render(ctx: RenderContext): ReactNode;
}

export interface RenderContext {
  profile: Profile;
  isOwner: boolean;
  /** the translated line a member sees above the read-only sources */
  readonlyNote: string;
}

/** The registry: order here is the order in the index. Rendering lives in SectionPage (it needs the session). */
export const SECTIONS: readonly SettingsSection[] = [
  {
    id: 'profile',
    group: 'you',
    icon: User,
    titleKey: 'settings.section.profile',
    ownerOnly: false,
    render: (c) => createElement(ProfileSection, { profile: c.profile }),
  },
  {
    id: 'appearance',
    group: 'you',
    icon: Palette,
    titleKey: 'settingsNav.section.appearance',
    ownerOnly: false,
    render: () => createElement(AppearanceSection),
  },
  {
    id: 'reading',
    group: 'you',
    icon: BookOpen,
    titleKey: 'settings.section.reading',
    ownerOnly: false,
    render: (c) => createElement(ReadingSettings, { isOwner: c.isOwner }),
  },
  {
    id: 'profiles',
    group: 'household',
    icon: Users,
    titleKey: 'settings.section.profiles',
    ownerOnly: true,
    peopleManagers: true,
    render: () => createElement(ProfilesSection),
  },
  {
    id: 'security',
    group: 'household',
    icon: Shield,
    titleKey: 'settings.section.security',
    ownerOnly: true,
    render: () => createElement(SecuritySection),
  },
  {
    id: 'sources',
    group: 'household',
    icon: Library,
    titleKey: 'settings.section.sources',
    ownerOnly: true,
    render: (c) =>
      c.isOwner
        ? createElement(SourcesSection, {})
        : createElement(
            Fragment,
            null,
            createElement('p', { className: 'text-small text-text-muted' }, c.readonlyNote),
            createElement(SourcesSection, { readOnly: true }),
          ),
  },
  {
    id: 'storage',
    group: 'server',
    icon: HardDrive,
    titleKey: 'storage.title',
    ownerOnly: true,
    render: () =>
      createElement(
        'div',
        { className: 'flex flex-col gap-8' },
        createElement(StorageSection),
        createElement(BackupSection),
      ),
  },
  {
    id: 'import',
    group: 'server',
    icon: Upload,
    titleKey: 'settings.section.import',
    ownerOnly: true,
    render: () => createElement(ImportSection),
  },
];

export const GROUPS: readonly { id: GroupId; titleKey: StringKey }[] = [
  { id: 'you', titleKey: 'settingsNav.group.you' },
  { id: 'household', titleKey: 'settingsNav.group.household' },
  { id: 'server', titleKey: 'settingsNav.group.server' },
];

export const SHORTCUTS: readonly {
  to: string;
  icon: LucideIcon;
  titleKey: StringKey;
  ownerOnly?: boolean;
}[] = [
  { to: '/monitor', icon: Activity, titleKey: 'monitor.title', ownerOnly: true },
  { to: '/downloads', icon: Download, titleKey: 'settingsNav.shortcut.downloads' },
  { to: '/following', icon: Rss, titleKey: 'settingsNav.shortcut.following' },
];

/** Old `/settings#<id>` anchors (and the removed "This device" section) map onto the new section ids. */
export const LEGACY_HASH: Record<string, SectionId> = { device: 'appearance' };

export const isSectionId = (value: string | undefined): value is SectionId =>
  SECTIONS.some((s) => s.id === value);
