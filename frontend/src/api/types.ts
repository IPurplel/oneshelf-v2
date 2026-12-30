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
  // an account per person (ARCHITECTURE §4.6)
  'ACCOUNTS_OFF',
  'SIGN_IN_FAILED',
  'SIGN_IN_LOCKED',
  'SIGN_UP_CLOSED',
  'SIGN_UP_LOCKED',
  'PASSWORD_REQUIRED',
  'PASSWORD_INVALID',
  'PASSWORD_CHANGE_REQUIRED',
  'USERNAME_TAKEN',
  'PROFILE_NAME_TAKEN',
  'PROFILE_LIMIT',
  'CANNOT_DELETE_OWNER',
  // phase 5 (Organise): a stale revision or order, a name this profile already uses, a cap reached (all 409)
  'EDIT_CONFLICT',
  'NAME_TAKEN',
  'LIMIT_REACHED',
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
  'STORAGE_UNAVAILABLE',
  'STORAGE_FULL',
  // limits per account and the owner's monitor (ARCHITECTURE §4.7)
  'DOWNLOADS_BLOCKED',
  'STORAGE_LIMIT',
  'ACCOUNT_SUSPENDED',
  'MONITOR_LOCKED',
  'NOT_DOWNLOADABLE',
  'IMPORT_INVALID',
  'BACKUP_RUNNING',
  'IMPORT_TOO_LARGE',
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
  /** IMPORT_INVALID: why the file was refused; SOURCE_UNAVAILABLE: `visitor_check` when the site asks for a human
   * (a stable word, never shown raw). */
  reason?: string;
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
  /** the owner lets this person add accounts for their own family */
  can_add_people?: boolean;
}
/** An account as its own person and whoever added it see it. */
export interface Person extends Profile {
  username: string | null;
  has_password: boolean;
  self_created?: boolean;
}
export interface PersonList {
  items: Person[];
}
/** Passwords are never logged, echoed or returned; the UI keeps them in component state only. */
export interface SignIn {
  username: string;
  password: string;
  client_label?: string;
}
/** Someone makes their own account; the look is chosen for them. */
export interface SignUp extends SignIn {
  name: string;
  ui_language: UiLanguage;
}
export interface OwnAccountUpdate {
  username?: string;
  current_password?: string;
  new_password?: string;
}
export interface PersonAccountUpdate {
  username?: string;
  password?: string;
  can_add_people?: boolean;
}
export interface ProfileCreate {
  name: string;
  avatar: string;
  color: ProfileColor;
  ui_language?: UiLanguage;
}
export interface PersonCreate extends ProfileCreate {
  username?: string;
  password?: string;
  can_add_people?: boolean;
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
  /** people sign in with a username; the picker lists only this browser's accounts */
  accounts_on?: boolean;
  /** anyone who reaches the app may make an account */
  sign_up_open?: boolean;
  /** someone else chose the password of a person who adds people */
  password_change_required?: boolean;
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

/** O-20: download the next N units while reading; 0 = off. */
export interface AutoDownloadSettings {
  next_units: 0 | 1 | 2 | 3;
}
export interface ProfileSettings {
  content_languages: string[];
  reader_pages: {
    mode: 'auto' | 'vertical' | 'paged';
    direction: 'auto' | 'ltr' | 'rtl';
    fit: 'auto' | 'width' | 'height' | 'original';
    /** two facing pages on a wide landscape screen; auto = on there */
    spread: 'auto' | 'single' | 'double';
  };
  reader_book: {
    theme: 'light' | 'sepia' | 'dark';
    font: 'serif' | 'sans';
    font_scale: number;
    line_height: number;
    /** the text column on a desktop */
    measure: 'normal' | 'wide';
  };
  auto_download: AutoDownloadSettings;
  /** Discover: the sources this profile's Discover draws from, in order. `null` = every visible source with the
   * `latest` capability; `[]` = none. Each profile sets its own. */
  discover_sources: string[] | null;
  /** Read-only here (set by the owner via E42); rejected in PATCH. */
  content_filter: ContentFilter;
}
/** PATCH body: any subset, nested objects merged; never `content_filter`. */
export type ProfileSettingsPatch = {
  content_languages?: string[];
  reader_pages?: Partial<ProfileSettings['reader_pages']>;
  reader_book?: Partial<ProfileSettings['reader_book']>;
  auto_download?: ProfileSettings['auto_download'];
  discover_sources?: string[] | null;
};

export interface SourceInfo {
  id: string;
  name: string;
  kinds: ContentType[];
  languages: string[] | null;
  capabilities: Capability[];
  homepage_url: string;
  /** the site's own search page, ready for an encoded query at its end */
  search_url?: string | null;
  attribution: string;
  enabled: boolean;
  status: 'ok' | 'disabled' | 'catalog_building' | 'unavailable';
  status_detail: string | null;
  rated: boolean;
  /** phase 3: may the server keep this source's units as files? */
  downloads: DownloadPolicy;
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
  /** phase 3: how many of this track's units are stored on the server */
  local_units: number;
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
  /** the source's own page (full description, larger cover) is still being read; absent = false */
  details_pending?: boolean;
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
  /** phase 3: stored on the server (`ready`), not stored (`none`), or stored but the disk is away */
  local: LocalState;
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
  /** offset: how far down the page the screen starts (0..1); only for pages taller than the screen (long strips) */
  | { type: 'pages'; page_index: number; page_count: number; offset?: number | null }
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
  /** the same unit as `next_unit_id`, with its number and title for the label */
  next_unit: { id: Id; track_id: Id; title: string | null; number: string | null } | null;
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
  /** phase 3: this unit is served from the server's own files */
  local: boolean;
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
  /** phase 5: EpubTextAnchor offsets are computed for this sanitizer version */
  sanitizer_version: number;
}

// ==== phase 5: Organise (CONTRACT, docs/plan/phase-5.md §4.3; mirror of backend/oneshelf/api/schemas.py) ====
// Everything here is per profile. Creates carry a client operation id (`op_id`, 8-64 of [A-Za-z0-9_-]): a replay
// with the same op_id answers 200 with the row made the first time (201 the first time), never a second row.

/** Content types a correction may set (never 'unknown'). */
export type CorrectableType = Exclude<ContentType, 'unknown'>;
export type StatsRange = '7d' | '30d' | '365d' | 'all';
export type SmartState = 'unread' | 'reading' | 'completed';
export type SmartSort = 'recent' | 'title' | 'added' | 'progress';
export type ShelfProgress = ShelfItem['progress'];
export type UnitRef = ContinueItem['unit'];

// ---- collections (E80-E84) ----
export interface CollectionCreate {
  op_id: string;
  /** 1-60 chars after trim */
  name: string;
  /** up to 500 chars; blank = none */
  description?: string | null;
}
/** Absent = unchanged; `description: null` clears it. */
export interface CollectionPatch {
  name?: string;
  description?: string | null;
}
export interface CollectionSummary {
  id: Id;
  name: string;
  description: string | null;
  /** members this profile may see (content filter and hidden sources applied) */
  item_count: number;
  /** up to 4, in collection order */
  cover_ids: string[];
  /** only with `?work_id=` on E80 */
  has_work: boolean | null;
  created_at: Iso;
  updated_at: Iso;
}
export interface CollectionList {
  items: CollectionSummary[];
}
export interface CollectionItem {
  work: WorkSummary;
  added_at: Iso;
  on_shelf: boolean;
  progress: ShelfProgress;
}
export interface CollectionDetail extends CollectionSummary {
  items: CollectionItem[];
  /** members hidden from this profile; they keep their slots when the visible ones are reordered */
  hidden_count: number;
}
export interface CollectionOrder {
  collection_ids: Id[];
}
/** Exactly the visible members, in their new order. */
export interface CollectionItemsOrder {
  work_ids: Id[];
}

// ---- tags (E85-E87) ----
export interface Tag {
  id: Id;
  name: string;
  work_count: number;
}
export interface TagList {
  items: Tag[];
}
export interface TagCreate {
  op_id: string;
  /** 1-40 chars after trim */
  name: string;
}
export interface TagPatch {
  name: string;
}
export interface WorkTags {
  work_id: Id;
  tags: Tag[];
}
/** The complete set, by name; unknown names create tags; at most 20. */
export interface WorkTagsWrite {
  names: string[];
}

// ---- notes (E88) ----
export interface Note {
  work_id: Id;
  /** "" when there is no note */
  text: string;
  /** 0 when there is no note */
  revision: number;
  updated_at: Iso | null;
}
/** Revision CAS: a stale base_revision answers 409 EDIT_CONFLICT; blank text deletes the note. */
export interface NoteWrite {
  text: string;
  base_revision: number;
}

// ---- bookmarks and highlights (E89-E92) ----
export interface Bookmark {
  id: Id;
  unit_id: Id;
  work_id: Id;
  locator: Locator;
  label: string | null;
  created_at: Iso;
  updated_at: Iso;
}
export interface BookmarkCreate {
  op_id: string;
  locator: Locator;
  label?: string | null;
}
export interface BookmarkPatch {
  label: string | null;
}
/** W3C TextPosition + TextQuote: offsets into the sanitized spine item's text for `sanitizer_version`. */
export interface EpubTextAnchor {
  type: 'epub_text';
  spine_index: number;
  spine_count: number;
  start: number;
  end: number;
  exact: string;
  prefix: string;
  suffix: string;
  sanitizer_version: number;
}
/** A rectangle on one page, in fractions of the page width and height. */
export interface PageRegionAnchor {
  type: 'page_region';
  page_index: number;
  page_count: number;
  x: number;
  y: number;
  w: number;
  h: number;
}
export type HighlightAnchor = EpubTextAnchor | PageRegionAnchor;
export interface Highlight {
  id: Id;
  unit_id: Id;
  work_id: Id;
  anchor: HighlightAnchor;
  note: string | null;
  created_at: Iso;
  updated_at: Iso;
}
export interface HighlightCreate {
  op_id: string;
  anchor: HighlightAnchor;
  note?: string | null;
}
export interface HighlightPatch {
  note: string | null;
}
export interface UnitAnnotations {
  unit_id: Id;
  bookmarks: Bookmark[];
  highlights: Highlight[];
}
export interface WorkAnnotationGroup {
  unit: UnitRef;
  bookmarks: Bookmark[];
  highlights: Highlight[];
}
export interface WorkAnnotations {
  work_id: Id;
  groups: WorkAnnotationGroup[];
}

// ---- reading history and stats (E93-E95) ----
export interface HistoryEntry {
  id: Id;
  work: WorkSummary;
  unit: UnitRef;
  started_at: Iso;
  ended_at: Iso;
  active_seconds: number;
  completed: boolean;
}
export interface HistoryPage {
  items: HistoryEntry[];
  /** opaque cursor for `?before=`; null on the last page */
  next_before: string | null;
}
export interface HistorySettings {
  enabled: boolean;
}
export interface StatsWork {
  work: WorkSummary;
  active_seconds: number;
}
export interface ReadingStats {
  range: StatsRange;
  tz: string;
  active_seconds: number;
  sessions: number;
  days_read: number;
  units_completed: number;
  works_read: number;
  current_streak_days: number;
  longest_streak_days: number;
  top_works: StatsWork[];
}

// ---- metadata corrections (E96) ----
export interface WorkCorrection {
  work_id: Id;
  /** null = the source's value is used */
  title: string | null;
  content_type: CorrectableType | null;
  reading_direction: Direction | null;
  source_title: string;
  source_content_type: ContentType;
  /** null when there is no correction */
  updated_at: Iso | null;
}
/** PUT replaces the whole correction; at least one field set (DELETE removes it). */
export interface WorkCorrectionWrite {
  title: string | null;
  content_type: CorrectableType | null;
  reading_direction: Direction | null;
}

// ---- smart shelves (E97-E99) ----
/** Empty lists and null booleans mean "any". */
export interface SmartQuery {
  v: 1;
  on_shelf: boolean | null;
  states: SmartState[];
  favorite: boolean | null;
  tags_all: Id[];
  tags_any: Id[];
  tags_none: Id[];
  collections_any: Id[];
  sources: string[];
  content_types: ContentType[];
  has_note: boolean | null;
  has_annotations: boolean | null;
  text: string;
  sort: SmartSort;
}
export interface SmartShelf {
  id: Id;
  name: string;
  query: SmartQuery;
  created_at: Iso;
  updated_at: Iso;
}
export interface SmartShelfList {
  items: SmartShelf[];
}
export interface SmartShelfCreate {
  op_id: string;
  name: string;
  query: SmartQuery;
}
export interface SmartShelfPatch {
  name?: string;
  query?: SmartQuery;
}
export interface SmartShelfOrder {
  smart_shelf_ids: Id[];
}
export interface SmartShelfItem {
  work: WorkSummary;
  entry: ShelfEntry | null;
  progress: ShelfProgress;
}
export interface SmartShelfItems {
  /** null for a preview of an unsaved query */
  smart_shelf_id: Id | null;
  items: SmartShelfItem[];
  truncated: boolean;
  /** how many the shelf holds, also when `limit` asked for fewer */
  total: number;
}

// ---- phase 3: files, downloads, import, backup (phase-3 plan §4.5) ----
export type DownloadPolicy = 'allowed' | 'off' | 'never';
export type LocalState = 'none' | 'ready' | 'unavailable';
export type JobKind = 'download' | 'import';
export type JobState = 'queued' | 'running' | 'waiting' | 'done' | 'failed' | 'cancelled';
export type WaitReason = 'backoff' | 'preempted' | 'storage' | 'space' | 'paused' | 'source_disabled';
export type SkipReason = 'already_local' | 'queued' | 'not_readable' | 'source_policy';
export type RootKind = 'data' | 'cache' | 'content' | 'backup';
export type RootState = 'ok' | 'unavailable' | 'unadopted';

export interface FileJob {
  id: Id;
  kind: JobKind;
  state: JobState;
  wait_reason: WaitReason | null;
  unit_id: Id | null;
  work_id: Id | null;
  work_title: string | null;
  cover_id: string | null;
  unit_label: string | null;
  source_id: string | null;
  pages_done: number | null;
  pages_total: number | null;
  received_bytes: number | null;
  total_bytes: number | null;
  attempts: number;
  next_attempt_at: Iso | null;
  /** A stable code; the UI maps it to text, never shows it. */
  error_code: string | null;
  /** A stable reason token (e.g. for IMPORT_INVALID); the UI maps it to text. */
  error_reason: string | null;
  unit_number: string | null;
  unit_volume: string | null;
  unit_title: string | null;
  created_at: Iso;
  updated_at: Iso;
  /** requested by the current profile */
  mine: boolean;
  /** The requester's profile name; sent to the owner only, null for everyone else. */
  requested_by_name: string | null;
}
export interface FileJobList {
  jobs: FileJob[];
  paused: boolean;
}
/** Exactly one of `unit_ids` / `track_id`. */
export interface DownloadRequest {
  unit_ids?: Id[];
  track_id?: Id;
  scope?: 'all' | 'unread';
}
export interface DownloadSkip {
  unit_id: Id;
  reason: SkipReason;
}
export interface DownloadResult {
  created: FileJob[];
  skipped: DownloadSkip[];
}
export interface StorageRoot {
  kind: RootKind;
  state: RootState;
  free_bytes: number | null;
  total_bytes: number | null;
}
export interface StorageStatus {
  roots: StorageRoot[];
  content_files: number;
  content_bytes: number;
  strays: number;
}
export interface DeleteFilesResult {
  deleted: number;
}
/** E55 (owner). */
export interface FilesSettings {
  backup_enabled: boolean;
  /** "HH:MM", server local time */
  backup_time: string;
  keep_daily: number;
  keep_weekly: number;
  downloads_paused: boolean;
  content_min_free_gib: number;
  source_downloads: Record<string, boolean>;
}
export interface BackupItem {
  name: string;
  created_at: Iso;
  size_bytes: number;
  schema_version: number;
  verified: boolean;
}
export interface BackupList {
  items: BackupItem[];
  running: boolean;
  last_error_code: string | null;
  next_run_at: Iso | null;
  location_state: RootState;
}

// ---- phase 4: follows, notifications, live events (docs/plan/phase-4.md §4.3; schemas.py) ----------
// Appended as one block after the phase-3 block (merged 2026-12-20).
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

// ---- the owner's monitor (ARCHITECTURE §4.7, E120-E127) ----
export interface MonitorDefaults {
  storage_gib: number;
  /** everyone but the owner, together */
  others_total_gib: number;
}
export interface MonitorLimits {
  /** null = the default */
  storage_gib: number | null;
  downloads_blocked: boolean;
  suspended: boolean;
}
/** An account with the people it added counted in: they are a number here, never a name. */
export interface MonitorAccount extends MonitorLimits {
  id: Id;
  name: string;
  avatar: string;
  color: ProfileColor;
  username: string | null;
  is_owner: boolean;
  created_at: Iso;
  added_people: number;
  devices: number;
  last_active_at: Iso | null;
  files: number;
  used_bytes: number;
  /** saved in the last 24 hours, and still waiting */
  downloads_24h: number;
  active_downloads: number;
}
export interface Monitor {
  now: Iso;
  disk_free_bytes: number | null;
  disk_total_bytes: number | null;
  saved_bytes: number;
  others_bytes: number;
  downloads_paused: boolean;
  defaults: MonitorDefaults;
  accounts: MonitorAccount[];
  deleted_accounts: { files: number; bytes: number };
}
export interface MonitorCancelled {
  cancelled: number;
}
export interface MonitorFilesDeleted {
  deleted: number;
  remaining: number;
}
