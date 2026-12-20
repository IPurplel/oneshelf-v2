// Merges every area file. Each area exports `en` and an `ar` typed against it.
import * as common from './common';
import * as downloads from './downloads';
import * as errors from './errors';
import * as following from './following';
import * as follows from './follows';
import * as home from './home';
import * as profiles from './profiles';
import * as reader from './reader';
import * as search from './search';
import * as settings from './settings';
import * as shelf from './shelf';
import * as shell from './shell';
import * as storage from './storage';
import * as updates from './updates';
import * as work from './work';

export const en = {
  ...common.en,
  ...errors.en,
  ...shell.en,
  ...profiles.en,
  ...home.en,
  ...search.en,
  ...shelf.en,
  ...follows.en,
  ...following.en,
  ...updates.en,
  ...work.en,
  ...settings.en,
  ...reader.en,
  ...downloads.en,
  ...storage.en,
} as const;

export const ar: { [K in keyof typeof en]: string } = {
  ...common.ar,
  ...errors.ar,
  ...shell.ar,
  ...profiles.ar,
  ...home.ar,
  ...search.ar,
  ...shelf.ar,
  ...follows.ar,
  ...following.ar,
  ...updates.ar,
  ...work.ar,
  ...settings.ar,
  ...reader.ar,
  ...downloads.ar,
  ...storage.ar,
};

export type StringKey = keyof typeof en;
