// Mirror of docs/plan/phase-1.md §3.1 / §3.2 (and backend/oneshelf/api/schemas.py). Contract file:
// changes go through the lead. Wire format is snake_case.

export type Id = string;
export type Iso = string;
export type UiLanguage = 'ar' | 'en';
export type ProfileColor = 'forest' | 'olive' | 'clay' | 'sky' | 'plum' | 'sand';
export type ContentType =
  'manga' | 'manhwa' | 'manhua' | 'comic' | 'book' | 'novel' | 'paper' | 'other' | 'unknown';
export type Direction = 'ltr' | 'rtl' | 'vertical';
export type Capability = 'search' | 'work' | 'catalog' | 'pages' | 'book_file' | 'latest';
/** link = open on the source; catalog = also list units (each opens on the source); read = pages inside OneShelf. */
export type AccessLevel = 'link' | 'catalog' | 'read';
export type UnitType = 'chapter' | 'one_shot' | 'special' | 'other';
export type Availability = 'available' | 'external' | 'unavailable' | 'unknown';
export type ReadState = 'unread' | 'partial' | 'read';
export type ContentRating = 'safe' | 'suggestive' | 'erotica' | 'pornographic';
/** 4-8 digits; Arabic-Indic and Persian digits are normalised to ASCII. Never logged, echoed or returned. */
export type Pin = string;

export const ERROR_CODES = [
  'VALIDATION_FAILED',
  'NOT_FOUND',
  'SETUP_REQUIRED',
  'SETUP_ALREADY_DONE',
  'PROFILE_REQUIRED',
  'PIN_REQUIRED',
  'PIN_INVALID',
  'PIN_LOCKED',
  'OWNER_REQUIRED',
  'PROFILE_NAME_TAKEN',
  'PROFILE_LIMIT',
  'CANNOT_DELETE_OWNER',
  'LANGUAGE_UNAVAILABLE',
  'CAPABILITY_UNAVAILABLE',
  'PROGRESS_CONFLICT',
  'UNIT_NOT_READABLE',
  'SOURCE_DISABLED',
  'ROBOTS_DISALLOWED',
  'SOURCE_RATE_LIMITED',
  'SOURCE_UNAVAILABLE',
  'CATALOG_BUILDING',
  'SOURCE_FAILED',
  'CONTENT_TOO_LARGE',
  'BOOK_INVALID',
  'NETWORK_NOT_TRUSTED',
  'HOST_NOT_ALLOWED',
  'ORIGIN_REJECTED',
  'INTERNAL',
] as const;
export type ErrorCode = (typeof ERROR_CODES)[number];

/** application/problem+json */
export interface Problem {
  type: string;
  title: string;
  status: number;
  code: ErrorCode;
  detail: string;
  retry_after?: number;
  errors?: { loc: (string | number)[]; msg: string }[];
  current?: Progress;
  profile_id?: Id;
  attempts_left?: number;
}

export interface Profile {
  id: Id;
  name: string;
  avatar: string;
  color: ProfileColor;
  is_owner: boolean;
  has_pin: boolean;
  ui_language: UiLanguage;
  created_at: Iso;
}
export interface ProfileCreate {
  name: string;
  avatar: string;
  color: ProfileColor;
  ui_language?: UiLanguage;
}
export interface SetupRequest extends ProfileCreate {
  pin: Pin;
}
export interface ProfileUpdate {
  name?: string;
  avatar?: string;
  color?: ProfileColor;
  ui_language?: UiLanguage;
}
export interface ProfileList {
  items: Profile[];
}
export interface SessionState {
  profile: Profile | null;
  setup_required: boolean;
  locked_profile_id: Id | null;
}
export interface SessionSelect {
  profile_id: Id;
  client_label?: string;
  pin?: Pin;
}
export interface PinChange {
  current_pin: Pin;
  new_pin: Pin;
}

export interface ContentFilter {
  mangadex: ContentRating[];
}

export interface ProfileSettings {
  content_languages: string[];
  reader_pages: {
    mode: 'auto' | 'vertical' | 'paged';
    direction: 'auto' | 'ltr' | 'rtl';
    fit: 'auto' | 'width' | 'height' | 'original';
  };
  reader_book: {
    theme: 'light' | 'sepia' | 'dark';
    font: 'serif' | 'sans';
    font_scale: number;
    line_height: number;
  };
  /** Read-only here (set by the owner via E42); rejected in PATCH. */
  content_filter: ContentFilter;
}
/** PATCH body: any subset, nested objects merged; never `content_filter`. */
export type ProfileSettingsPatch = {
  content_languages?: string[];
  reader_pages?: Partial<ProfileSettings['reader_pages']>;
  reader_book?: Partial<ProfileSettings['reader_book']>;
};

export interface SourceInfo {
  id: string;
  name: string;
  kinds: ContentType[];
  languages: string[] | null;
  capabilities: Capability[];
  homepage_url: string;
  attribution: string;
  enabled: boolean;
  status: 'ok' | 'disabled' | 'catalog_building' | 'unavailable';
  status_detail: string | null;
  rated: boolean;
  settings: Record<string, unknown>;
  /** non-empty only for WEBTOON and Tapas: the choices of the owner-set `settings.access` (E19) */
  access_levels: AccessLevel[];
}
export interface SourceList {
  items: SourceInfo[];
}
export interface SourcePatch {
  enabled?: boolean;
  settings?: Record<string, unknown>;
}

export interface Listing {
  source_id: string;
  source_key: string;
  title: string;
  alt_titles: string[];
  description: string | null;
  creator: string | null;
  content_type: ContentType;
  original_language: string | null;
  languages: string[];
  content_rating: ContentRating | null;
  cover_id: string | null;
  source_url: string | null;
}
export interface SearchPage {
  source_id: string;
  query: string;
  page: number;
  items: Listing[];
  next_page: number | null;
  resolved_from_url: boolean;
  /** results of this page dropped by the profile's content filter */
  hidden_by_filter: number;
}

/** E44 GET/PUT /tracks/{id}/preferences */
export interface TrackPreferences {
  track_id: string;
  preferred_groups: string[];
  /** distinct group names in the track's units, most units first */
  groups: string[];
}
export interface TrackPreferencesWrite {
  /** at most 5, each 1-80 chars after trim; order kept, duplicates dropped by the server */
  preferred_groups: string[];
}
/** E45 GET/PUT /profiles/{id}/hidden-sources (owner; decision O-8) */
export interface HiddenSources {
  source_ids: string[];
}

export interface ResolveRequest {
  source_id: string;
  source_key: string;
  language?: string;
}
export interface ResolveResponse {
  work_id: Id;
  track_id: Id;
  created: boolean;
}

export interface CatalogStatus {
  fetched_at: Iso | null;
  complete: boolean;
  unit_count: number;
  refreshing: boolean;
}
export interface Track {
  id: Id;
  work_id: Id;
  source_id: string;
  source_key: string;
  language: string;
  title: string;
  source_url: string | null;
  cover_id: string | null;
  reading_direction: Direction;
  catalog: CatalogStatus;
}
export interface WorkSummary {
  id: Id;
  title: string;
  content_type: ContentType;
  creator: string | null;
  cover_id: string | null;
}
export interface WorkDetail extends WorkSummary {
  original_title: string | null;
  description: string | null;
  content_rating: ContentRating | null;
  tracks: Track[];
}
export interface WorkLanguages {
  items: { source_id: string; source_key: string; languages: string[] }[];
}
export interface TrackCreate {
  source_id: string;
  language: string;
}

export interface Unit {
  id: Id;
  track_id: Id;
  title: string | null;
  number: string | null;
  volume: string | null;
  unit_type: UnitType;
  order: number;
  published_at: Iso | null;
  availability: Availability;
  external_url: string | null;
  groups: string[];
  missing: boolean;
}
export interface UnitList {
  track_id: Id;
  units: Unit[];
  catalog: CatalogStatus;
  refresh_error: { code: ErrorCode; retry_after: number | null } | null;
}

export interface ShelfEntry {
  work_id: Id;
  added_at: Iso;
  updated_at: Iso;
  is_favorite: boolean;
  completed_at: Iso | null;
}
export interface ShelfEntryState {
  entry: ShelfEntry | null;
}
export interface ShelfPatch {
  is_favorite?: boolean;
  completed?: boolean;
}
export interface ShelfItem {
  work: WorkSummary;
  entry: ShelfEntry;
  progress: { last_unit_id: Id | null; last_read_at: Iso | null; read_units: number; total_units: number };
}
export interface ShelfList {
  items: ShelfItem[];
}

export type Locator =
  | { type: 'pages'; page_index: number; page_count: number }
  | { type: 'epub'; spine_index: number; progression: number; spine_count: number };
export interface Progress {
  unit_id: Id;
  work_id: Id;
  state: ReadState;
  locator: Locator | null;
  fraction: number | null;
  revision: number;
  client_id: string | null;
  client_label: string | null;
  updated_at: Iso | null;
}
export interface ProgressWrite {
  base_revision: number;
  locator: Locator;
  fraction: number;
  client_id: string;
  client_label?: string;
  state?: 'partial' | 'read';
}
export interface MarkRead {
  read: boolean;
}
export interface WorkProgress {
  work_id: Id;
  last_unit_id: Id | null;
  last_read_at: Iso | null;
  units: Record<Id, { state: ReadState; fraction: number | null }>;
}
export interface ContinueItem {
  work: WorkSummary;
  unit: { id: Id; track_id: Id; title: string | null; number: string | null };
  state: ReadState;
  fraction: number | null;
  updated_at: Iso;
  next_unit_id: Id | null;
}
export interface ContinueList {
  items: ContinueItem[];
}

export interface ReaderContext {
  unit: Unit;
  track: Track;
  work: WorkSummary;
  kind: 'pages' | 'epub' | 'external' | 'unavailable';
  page_source: 'images' | 'pdf' | null;
  prev_unit_id: Id | null;
  next_unit_id: Id | null;
  reading_direction: Direction;
  attribution: string;
}
export interface PageList {
  unit_id: Id;
  count: number;
  version: string;
  from_cache: boolean;
  pages: { index: number; url: string; cached: boolean; aspect: number | null }[];
}
export interface BookPreparing {
  status: 'preparing';
  received_bytes: number;
  total_bytes: number | null;
}
export interface BookManifest {
  unit_id: Id;
  title: string;
  language: string | null;
  direction: 'ltr' | 'rtl';
  spine: { index: number; url: string; linear: boolean }[];
  toc: { label: string; spine_index: number; fragment: string | null; depth: number }[];
}

// ---- phase 4: follows, notifications, live events (docs/plan/phase-4.md §4.3; schemas.py) ----------
// Appended as one block (phase 3 also appends to this file; the rebase keeps both blocks).
export type FollowCheckState = 'pending' | 'ok' | 'suspicious' | 'error';
export type LiveEventType = 'hello' | 'notification' | 'notifications_read' | 'follow' | 'units' | 'resync';

/** E62 body. Without an explicit opt-in a follow never downloads (INV-9). */
export interface FollowWrite {
  notify?: boolean;
  download_new?: boolean;
}
export interface FollowItem {
  track_id: Id;
  work_id: Id;
  work_title: string;
  cover_id: string | null;
  source_id: string;
  language: string;
  notify: boolean;
  download_new: boolean;
  /** false until downloads exist for this source (phase 3 wiring, source policy): hide the opt-in */
  download_allowed: boolean;
  created_at: Iso;
  /** released units in unread notifications that this profile has not opened yet */
  new_units: number;
  check_state: FollowCheckState;
  last_check_at: Iso | null;
  next_check_at: Iso | null;
}
export interface FollowList {
  items: FollowItem[];
}
export interface TrackFollow {
  track_id: Id;
  source_id: string;
  language: string;
  followable: boolean;
  following: FollowItem | null;
  /** released units of this track in unread notifications, reading order */
  new_unit_ids: Id[];
}
/** E61 */
export interface WorkFollows {
  work_id: Id;
  tracks: TrackFollow[];
}
/** E63: restore with E64 until undo_until */
export interface FollowRemoved {
  track_id: Id;
  undo_until: Iso;
}
/** E69 */
export interface FollowCheckRequested {
  track_id: Id;
  queued: boolean;
  next_check_at: Iso | null;
}
export interface NotificationUnit {
  unit_id: Id;
  number: string | null;
  title: string | null;
}
export interface Notification {
  id: Id;
  kind: 'release';
  work_id: Id;
  work_title: string;
  cover_id: string | null;
  track_id: Id;
  source_id: string;
  language: string;
  unit_count: number;
  units: NotificationUnit[];
  created_at: Iso;
  read: boolean;
}
/** E65: newest first; pass next_before as ?before= for the next page */
export interface NotificationPage {
  items: Notification[];
  unread: number;
  next_before: string | null;
}
/** E66: exactly one of ids, work_id or all */
export type NotificationsRead = { ids: Id[] } | { work_id: Id } | { all: true };
export interface NotificationsReadResult {
  unread: number;
}
/** E67: the nav badge and the per-work "new chapters" badges (only works with new_units > 0) */
export interface FollowSummary {
  unread: number;
  works: { work_id: Id; new_units: number }[];
}
/** The JSON data of one E68 server-sent event (thin: refetch what you show) */
export interface LiveEvent {
  type: LiveEventType;
  unread?: number | null;
  work_id?: Id | null;
  track_id?: Id | null;
  notification_id?: Id | null;
  check_state?: FollowCheckState | null;
}
