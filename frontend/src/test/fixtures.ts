import type { Profile, SessionState } from '../api/types';

// Real names, real Arabic: DESIGN.md S-5 forbids placeholder content, tests included where it ends up on screen.
export const owner: Profile = {
  id: 'p-owner',
  name: 'سارة',
  avatar: '🌿',
  color: 'forest',
  is_owner: true,
  has_pin: true,
  ui_language: 'ar',
  created_at: '2026-12-01T08:00:00Z',
};
export const member: Profile = {
  id: 'p-member',
  name: 'Omar',
  avatar: 'OM',
  color: 'sky',
  is_owner: false,
  has_pin: false,
  ui_language: 'en',
  created_at: '2026-12-02T08:00:00Z',
};
export const sessionFor = (profile: Profile): SessionState => ({
  profile,
  setup_required: false,
  locked_profile_id: null,
});
export const sessionNone: SessionState = { profile: null, setup_required: false, locked_profile_id: null };
export const sessionSetup: SessionState = { profile: null, setup_required: true, locked_profile_id: null };
export const sessionLocked: SessionState = {
  profile: null,
  setup_required: false,
  locked_profile_id: owner.id,
};
