// Merges every area file. Each area exports `en` and an `ar` typed against it.

// phase 5 (Organise)
import * as accounts from './accounts';
import * as annotations from './annotations';
import * as collections from './collections';
import * as common from './common';
import * as discover from './discover';
import * as downloads from './downloads';
import * as errors from './errors';
import * as following from './following';
import * as follows from './follows';
import * as history from './history';
import * as home from './home';
import * as monitor from './monitor';
import * as organise from './organise';
import * as profiles from './profiles';
import * as reader from './reader';
import * as search from './search';
import * as settings from './settings';
import * as settingsHousehold from './settingsHousehold';
import * as settingsNav from './settingsNav';
import * as settingsProfile from './settingsProfile';
import * as settingsReading from './settingsReading';
import * as settingsServer from './settingsServer';
import * as settingsSources from './settingsSources';
import * as shelf from './shelf';
import * as shell from './shell';
import * as smart from './smart';
import * as stage from './stage';
import * as storage from './storage';
import * as updates from './updates';
import * as work from './work';

export const en = {
  ...accounts.en,
  ...common.en,
  ...errors.en,
  ...shell.en,
  ...profiles.en,
  ...home.en,
  ...discover.en,
  ...search.en,
  ...shelf.en,
  ...follows.en,
  ...following.en,
  ...updates.en,
  ...work.en,
  ...settings.en,
  ...reader.en,
  ...downloads.en,
  ...stage.en,
  ...storage.en,
  ...collections.en,
  ...organise.en,
  ...annotations.en,
  ...smart.en,
  ...history.en,
  ...settingsNav.en,
  ...settingsProfile.en,
  ...settingsReading.en,
  ...settingsHousehold.en,
  ...settingsSources.en,
  ...settingsServer.en,
  ...monitor.en,
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  ...accounts.ar,
  ...common.ar,
  ...errors.ar,
  ...shell.ar,
  ...profiles.ar,
  ...home.ar,
  ...discover.ar,
  ...search.ar,
  ...shelf.ar,
  ...follows.ar,
  ...following.ar,
  ...updates.ar,
  ...work.ar,
  ...settings.ar,
  ...reader.ar,
  ...downloads.ar,
  ...stage.ar,
  ...storage.ar,
  ...collections.ar,
  ...organise.ar,
  ...annotations.ar,
  ...smart.ar,
  ...history.ar,
  ...settingsNav.ar,
  ...settingsProfile.ar,
  ...settingsReading.ar,
  ...settingsHousehold.ar,
  ...settingsSources.ar,
  ...settingsServer.ar,
  ...monitor.ar,
};

export type StringKey = keyof typeof en;
