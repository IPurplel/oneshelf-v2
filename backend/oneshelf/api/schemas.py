"""Every request/response model of phase 1 (CONTRACT FILE; docs/plan/phase-1.md 3.1) plus converters.

Same names and fields as frontend/src/api/types.ts; snake_case on the wire. Optional fields are always present
(as null). PIN fields are SecretStr and are normalised to ASCII digits; they are never echoed or logged.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from oneshelf.library.catalog_read import (
    TrackRow,
    UnitRow,
    WorkRow,
    cover_id_for,
    effective_direction,
)
from oneshelf.profiles import pin as pin_mod
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults

Id = str
Iso = str
UiLanguage = Literal["ar", "en"]
ProfileColor = Literal["forest", "olive", "clay", "sky", "plum", "sand"]
ContentType = Literal["manga", "manhwa", "manhua", "comic", "book", "novel", "paper", "other", "unknown"]
Direction = Literal["ltr", "rtl", "vertical"]
Capability = Literal["search", "work", "catalog", "pages", "book_file", "latest"]
AccessLevel = Literal["link", "catalog", "read"]
UnitType = Literal["chapter", "one_shot", "special", "other"]
Availability = Literal["available", "external", "unavailable", "unknown"]
ReadState = Literal["unread", "partial", "read"]
DownloadPolicy = Literal["allowed", "off", "never"]
LocalState = Literal["none", "ready", "unavailable"]
ContentRating = Literal["safe", "suggestive", "erotica", "pornographic"]

ErrorCode = Literal[
    "VALIDATION_FAILED",
    "NOT_FOUND",
    "SETUP_REQUIRED",
    "SETUP_ALREADY_DONE",
    "PROFILE_REQUIRED",
    "PIN_REQUIRED",
    "PIN_INVALID",
    "PIN_LOCKED",
    "OWNER_REQUIRED",
    "PROFILE_NAME_TAKEN",
    "PROFILE_LIMIT",
    "CANNOT_DELETE_OWNER",
    "LANGUAGE_UNAVAILABLE",
    "CAPABILITY_UNAVAILABLE",
    "PROGRESS_CONFLICT",
    "UNIT_NOT_READABLE",
    "SOURCE_DISABLED",
    "ROBOTS_DISALLOWED",
    "SOURCE_RATE_LIMITED",
    "SOURCE_UNAVAILABLE",
    "CATALOG_BUILDING",
    "SOURCE_FAILED",
    "CONTENT_TOO_LARGE",
    "BOOK_INVALID",
    "STORAGE_UNAVAILABLE",
    "STORAGE_FULL",
    "NOT_DOWNLOADABLE",
    "IMPORT_INVALID",
    "IMPORT_TOO_LARGE",
    "BACKUP_RUNNING",
    "NETWORK_NOT_TRUSTED",
    "HOST_NOT_ALLOWED",
    "ORIGIN_REJECTED",
    "INTERNAL",
]


def _normalise_pin(value: SecretStr) -> SecretStr:
    try:
        return SecretStr(pin_mod.normalize_pin(value.get_secret_value()))
    except ValueError as e:
        raise ValueError(str(e)) from None  # message never contains the value


Pin = Annotated[SecretStr, AfterValidator(_normalise_pin)]
"""4-8 digits; Arabic-Indic / Persian digits are normalised to ASCII; never logged, echoed or returned."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- errors ---------------------------------------------------------------------------------
class ProblemError(_Model):
    loc: list[str | int]
    msg: str


class Progress(_Model):
    unit_id: Id
    work_id: Id
    state: ReadState
    locator: Locator | None = None
    fraction: float | None = None
    revision: int
    client_id: str | None = None
    client_label: str | None = None
    updated_at: Iso | None = None


class Problem(_Model):
    type: str
    title: str
    status: int
    code: ErrorCode
    detail: str
    retry_after: float | None = None
    errors: list[ProblemError] | None = None
    current: Progress | None = None
    profile_id: Id | None = None
    attempts_left: int | None = None
    reason: str | None = None  # IMPORT_INVALID: why the file was refused


# ---- profiles / session ---------------------------------------------------------------------
class Profile(_Model):
    id: Id
    name: str
    avatar: str
    color: ProfileColor
    is_owner: bool
    has_pin: bool
    ui_language: UiLanguage
    created_at: Iso


class ProfileCreate(_Strict):
    name: str = Field(min_length=1, max_length=40)
    avatar: str = Field(min_length=1, max_length=16)
    color: ProfileColor
    ui_language: UiLanguage | None = None


class SetupRequest(ProfileCreate):
    pin: Pin


class ProfileUpdate(_Strict):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    avatar: str | None = Field(default=None, min_length=1, max_length=16)
    color: ProfileColor | None = None
    ui_language: UiLanguage | None = None


class ProfileList(_Model):
    items: list[Profile]


class SessionState(_Model):
    profile: Profile | None
    setup_required: bool
    locked_profile_id: Id | None = None


class SessionSelect(_Strict):
    profile_id: Id
    client_label: str | None = Field(default=None, max_length=40)
    pin: Pin | None = None


class PinChange(_Strict):
    current_pin: Pin
    new_pin: Pin


class ContentFilter(_Strict):
    mangadex: list[ContentRating]

    @field_validator("mangadex")
    @classmethod
    def _normalise(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("at least one rating is required")
        return [r for r in defaults.CONTENT_RATINGS if r in set(v)]


class ReaderPagesSettings(_Strict):
    mode: Literal["auto", "vertical", "paged"]
    direction: Literal["auto", "ltr", "rtl"]
    fit: Literal["auto", "width", "height", "original"]


class ReaderBookSettings(_Strict):
    theme: Literal["light", "sepia", "dark"]
    font: Literal["serif", "sans"]
    font_scale: float = Field(ge=0.8, le=2.0)
    line_height: float = Field(ge=1.2, le=2.2)


class AutoDownloadSettings(_Strict):
    """O-20 / INV-8: download the next N units while reading; 0 = off (the default)."""

    next_units: int = Field(ge=0, le=defaults.AUTO_DOWNLOAD_MAX_NEXT, strict=True)


class ProfileSettingsPatch(_Strict):
    """PATCH /me/settings body: every key optional; nested objects are merged key by key (documented shape; the
    route validates the merged result)."""

    content_languages: list[str] | None = Field(default=None, min_length=1, max_length=10)
    reader_pages: dict[str, Any] | None = None
    reader_book: dict[str, Any] | None = None
    auto_download: AutoDownloadSettings | None = None


class ProfileSettings(_Model):
    content_languages: list[str] = Field(min_length=1, max_length=10)
    reader_pages: ReaderPagesSettings
    reader_book: ReaderBookSettings
    auto_download: AutoDownloadSettings
    content_filter: ContentFilter  # READ-ONLY here (set by the owner via E42)


# ---- sources / catalogue --------------------------------------------------------------------
class SourceInfo(_Model):
    id: str
    name: str
    kinds: list[ContentType]
    languages: list[str] | None
    capabilities: list[Capability]
    homepage_url: str
    attribution: str
    enabled: bool
    status: Literal["ok", "disabled", "catalog_building", "unavailable"]
    status_detail: str | None = None
    rated: bool
    settings: dict[str, Any]
    access_levels: list[AccessLevel] = []  # non-empty only for WEBTOON/Tapas: the owner-set `settings.access`
    downloads: DownloadPolicy = "off"  # phase 3: may units of this source be downloaded permanently (O-16)


class SourceList(_Model):
    items: list[SourceInfo]


class SourcePatch(_Strict):
    enabled: bool | None = None
    settings: dict[str, Any] | None = None


class Listing(_Model):
    source_id: str
    source_key: str
    title: str
    alt_titles: list[str] = []
    description: str | None = None
    creator: str | None = None
    content_type: ContentType = "unknown"
    original_language: str | None = None
    languages: list[str] = []
    content_rating: ContentRating | None = None
    cover_id: str | None = None
    source_url: str | None = None


class SearchPage(_Model):
    source_id: str
    query: str
    page: int
    items: list[Listing]
    next_page: int | None = None
    resolved_from_url: bool = False
    hidden_by_filter: int = 0  # results of this page dropped by the profile's content filter (4.5)


def _clean_names(v: list[str], *, max_items: int, max_chars: int, what: str) -> list[str]:
    """Trim, reject empty/too-long, deduplicate keeping order, cap the count."""
    out: list[str] = []
    for raw in v:
        name = raw.strip()
        if not name:
            raise ValueError(f"{what} must not be empty")
        if len(name) > max_chars:
            raise ValueError(f"{what} must be at most {max_chars} characters")
        if name not in out:
            out.append(name)
    if len(out) > max_items:
        raise ValueError(f"at most {max_items} {what}s")
    return out


class TrackPreferences(_Model):
    """E44: a profile's preferred scanlation groups for one track, plus the groups its units carry."""

    track_id: Id
    preferred_groups: list[str]
    groups: list[str]  # distinct names in the track's units, most units first


class TrackPreferencesWrite(_Strict):
    preferred_groups: list[str]

    @field_validator("preferred_groups")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return _clean_names(
            v,
            max_items=defaults.TRACK_PREF_MAX_GROUPS,
            max_chars=defaults.TRACK_PREF_GROUP_MAX_CHARS,
            what="group",
        )


class HiddenSources(_Strict):
    """E45 (owner decision O-8): source ids hidden from one profile (stored as profile setting `hidden_sources`)."""

    source_ids: list[str]

    @field_validator("source_ids")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return _clean_names(v, max_items=defaults.HIDDEN_SOURCES_MAX, max_chars=40, what="source id")


class ResolveRequest(_Strict):
    source_id: str
    source_key: str
    language: str | None = None


class ResolveResponse(_Model):
    work_id: Id
    track_id: Id
    created: bool


class CatalogStatus(_Model):
    fetched_at: Iso | None
    complete: bool
    unit_count: int
    refreshing: bool = False


class Track(_Model):
    id: Id
    work_id: Id
    source_id: str
    source_key: str
    language: str
    title: str
    source_url: str | None = None
    cover_id: str | None = None
    reading_direction: Direction
    catalog: CatalogStatus
    local_units: int = 0  # phase 3: units of this track with a usable permanent file (memory only)


class WorkSummary(_Model):
    id: Id
    title: str
    content_type: ContentType
    creator: str | None = None
    cover_id: str | None = None


class WorkDetail(WorkSummary):
    original_title: str | None = None
    description: str | None = None
    content_rating: ContentRating | None = None
    tracks: list[Track]


class WorkLanguageItem(_Model):
    source_id: str
    source_key: str
    languages: list[str]


class WorkLanguages(_Model):
    items: list[WorkLanguageItem]


class TrackCreate(_Strict):
    source_id: str
    language: str


class Unit(_Model):
    id: Id
    track_id: Id
    title: str | None = None
    number: str | None = None
    volume: str | None = None
    unit_type: UnitType
    order: float
    published_at: Iso | None = None
    availability: Availability
    external_url: str | None = None
    groups: list[str]
    missing: bool
    local: LocalState = "none"  # phase 3: a permanent file on the content disk (INV-11)


class RefreshError(_Model):
    code: ErrorCode
    retry_after: float | None = None


class UnitList(_Model):
    track_id: Id
    units: list[Unit]
    catalog: CatalogStatus
    refresh_error: RefreshError | None = None


# ---- shelf / progress -----------------------------------------------------------------------
class ShelfEntry(_Model):
    work_id: Id
    added_at: Iso
    updated_at: Iso
    is_favorite: bool
    completed_at: Iso | None = None


class ShelfEntryState(_Model):
    entry: ShelfEntry | None


class ShelfPatch(_Strict):
    is_favorite: bool | None = None
    completed: bool | None = None


class ShelfProgress(_Model):
    last_unit_id: Id | None = None
    last_read_at: Iso | None = None
    read_units: int
    total_units: int


class ShelfItem(_Model):
    work: WorkSummary
    entry: ShelfEntry
    progress: ShelfProgress


class ShelfList(_Model):
    items: list[ShelfItem]


class PagesLocator(_Strict):
    type: Literal["pages"]
    page_index: int = Field(ge=0)
    page_count: int = Field(ge=1)

    @model_validator(mode="after")
    def _bounds(self) -> PagesLocator:
        if self.page_index >= self.page_count:
            raise ValueError("page_index must be below page_count")
        return self


class EpubLocator(_Strict):
    type: Literal["epub"]
    spine_index: int = Field(ge=0)
    progression: float = Field(ge=0, le=1)
    spine_count: int = Field(ge=1)


Locator = Annotated[PagesLocator | EpubLocator, Field(discriminator="type")]
Progress.model_rebuild()


class ProgressWrite(_Strict):
    base_revision: int = Field(ge=0)
    locator: Locator
    fraction: float = Field(ge=0, le=1)
    client_id: str = Field(min_length=1, max_length=64)
    client_label: str | None = Field(default=None, max_length=40)
    state: Literal["partial", "read"] | None = None


class MarkRead(_Strict):
    read: bool


class UnitProgressState(_Model):
    state: ReadState
    fraction: float | None = None


class WorkProgress(_Model):
    work_id: Id
    last_unit_id: Id | None = None
    last_read_at: Iso | None = None
    units: dict[Id, UnitProgressState]


class ContinueUnit(_Model):
    id: Id
    track_id: Id
    title: str | None = None
    number: str | None = None


class ContinueItem(_Model):
    work: WorkSummary
    unit: ContinueUnit
    state: ReadState
    fraction: float | None = None
    updated_at: Iso
    next_unit_id: Id | None = None


class ContinueList(_Model):
    items: list[ContinueItem]


# ---- reader ---------------------------------------------------------------------------------
class ReaderContext(_Model):
    unit: Unit
    track: Track
    work: WorkSummary
    kind: Literal["pages", "epub", "external", "unavailable"]
    page_source: Literal["images", "pdf"] | None = None
    prev_unit_id: Id | None = None
    next_unit_id: Id | None = None
    reading_direction: Direction
    attribution: str
    local: bool = False  # phase 3: the unit opens from a permanent local file


class PageItem(_Model):
    index: int
    url: str
    cached: bool
    aspect: float | None = None


class PageList(_Model):
    unit_id: Id
    count: int
    version: str
    from_cache: bool
    pages: list[PageItem]


class BookPreparing(_Model):
    status: Literal["preparing"] = "preparing"
    received_bytes: int
    total_bytes: int | None = None


class SpineItem(_Model):
    index: int
    url: str
    linear: bool


class TocItem(_Model):
    label: str
    spine_index: int
    fragment: str | None = None
    depth: int


class BookManifest(_Model):
    unit_id: Id
    title: str
    language: str | None = None
    direction: Literal["ltr", "rtl"]
    spine: list[SpineItem]
    toc: list[TocItem]


# ---- system ---------------------------------------------------------------------------------
class Health(_Model):
    status: Literal["ok"] = "ok"
    version: str
    schema_version: int


class Ready(_Model):
    ready: bool
    reason: str | None = None


# ---- converters -----------------------------------------------------------------------------
def profile_schema(row: ProfileRow) -> Profile:
    return Profile(
        id=row.id,
        name=row.name,
        avatar=row.avatar,
        color=row.color,
        is_owner=row.is_owner,
        has_pin=row.has_pin,
        ui_language=row.ui_language,
        created_at=row.created_at,
    )


def work_summary(row: WorkRow, cover_id: str | None) -> WorkSummary:
    return WorkSummary(
        id=row.id,
        title=row.title,
        content_type=row.content_type,
        creator=row.creator,
        cover_id=cover_id,
    )


def track_schema(row: TrackRow, content_type: str, unit_count: int) -> Track:
    return Track(
        id=row.id,
        work_id=row.work_id,
        source_id=row.source_id,
        source_key=row.source_key,
        language=row.language,
        title=row.title,
        source_url=row.source_url,
        cover_id=cover_id_for(row.source_id, row.cover_url) if row.cover_url else None,
        reading_direction=effective_direction(row.reading_direction, content_type),
        catalog=CatalogStatus(
            fetched_at=row.catalog_fetched_at,
            complete=row.catalog_complete,
            unit_count=unit_count,
            refreshing=False,
        ),
    )


def unit_schema(row: UnitRow) -> Unit:
    return Unit(
        id=row.id,
        track_id=row.track_id,
        title=row.title,
        number=row.number,
        volume=row.volume,
        unit_type=row.unit_type,
        order=row.source_order,
        published_at=row.published_at,
        availability=row.availability,
        external_url=row.external_url,
        groups=list(row.groups),
        missing=row.missing_since is not None,
    )


# ---- phase 3: files (E46-E56; docs/plan/phase-3.md 4.5) ----------------------------------------------------
JobKind = Literal["download", "import"]
JobState = Literal["queued", "running", "waiting", "done", "failed", "cancelled"]
WaitReason = Literal["backoff", "preempted", "storage", "space", "paused", "source_disabled"]
SkipReason = Literal["already_local", "queued", "not_readable", "source_policy"]
RootKind = Literal["data", "cache", "content", "backup"]
RootState = Literal["ok", "unavailable", "unadopted"]


class FileJob(_Model):
    id: Id
    kind: JobKind
    state: JobState
    wait_reason: WaitReason | None = None
    unit_id: Id | None = None
    work_id: Id | None = None
    work_title: str | None = None
    unit_label: str | None = None
    source_id: str | None = None
    pages_done: int | None = None
    pages_total: int | None = None
    received_bytes: int | None = None
    total_bytes: int | None = None
    attempts: int
    next_attempt_at: Iso | None = None
    error_code: str | None = None
    error_reason: str | None = None  # stable token for IMPORT_INVALID etc.; UI maps it to text
    unit_number: str | None = None
    unit_volume: str | None = None
    unit_title: str | None = None
    created_at: Iso
    updated_at: Iso
    mine: bool
    requested_by_name: str | None = None  # the owner's view only; a member sees only their own jobs, no names


class FileJobList(_Model):
    jobs: list[FileJob]
    paused: bool


class DownloadRequest(_Strict):
    """Exactly one of ``unit_ids`` / ``track_id``."""

    unit_ids: list[Id] | None = Field(
        default=None, min_length=1, max_length=defaults.DOWNLOAD_REQUEST_MAX_UNITS
    )
    track_id: Id | None = None
    scope: Literal["all", "unread"] = "all"

    @model_validator(mode="after")
    def _exactly_one(self) -> DownloadRequest:
        if (self.unit_ids is None) == (self.track_id is None):
            raise ValueError("give exactly one of unit_ids and track_id")
        return self


class DownloadSkip(_Model):
    unit_id: Id
    reason: SkipReason


class DownloadResult(_Model):
    created: list[FileJob]
    skipped: list[DownloadSkip]


class StorageRoot(_Model):
    kind: RootKind
    state: RootState
    free_bytes: int | None = None
    total_bytes: int | None = None


class StorageStatus(_Model):
    roots: list[StorageRoot]
    content_files: int
    content_bytes: int
    strays: int


class DeleteFilesResult(_Model):
    deleted: int


class FilesSettings(_Strict):
    """E55 (owner). Same fields as ``files.household_repo.FilesSettings``."""

    backup_enabled: bool = True
    backup_time: str = Field(default=defaults.BACKUP_TIME_DEFAULT, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    keep_daily: int = Field(default=defaults.BACKUP_KEEP_DAILY_DEFAULT, ge=1, le=60)
    keep_weekly: int = Field(default=defaults.BACKUP_KEEP_WEEKLY_DEFAULT, ge=0, le=52)
    downloads_paused: bool = False
    content_min_free_gib: int = Field(
        default=defaults.CONTENT_MIN_FREE_BYTES_DEFAULT // defaults.GiB, ge=1, le=10_000
    )
    source_downloads: dict[str, bool] = Field(default_factory=dict)


class BackupItem(_Model):
    name: str
    created_at: Iso
    size_bytes: int
    schema_version: int
    verified: bool


class BackupList(_Model):
    items: list[BackupItem]
    running: bool
    last_error_code: str | None = None
    next_run_at: Iso | None = None
    location_state: RootState


# ---- phase 4: follows, notifications, live events (docs/plan/phase-4.md §4.3) ------------------------
# Appended as one block after the phase-3 block (merged 2026-12-20).
FollowCheckState = Literal["pending", "ok", "suspicious", "error"]
LiveEventType = Literal["hello", "notification", "notifications_read", "follow", "units", "resync"]


class FollowWrite(_Strict):
    """E62 body. A follow never downloads unless the profile opts in here (INV-9)."""

    notify: bool = True
    download_new: bool = False


class FollowItem(_Model):
    """One active follow of the calling profile (E60 list, E61 work view, E62/E64 answers)."""

    track_id: Id
    work_id: Id
    work_title: str
    cover_id: str | None
    source_id: str
    language: str
    notify: bool
    download_new: bool
    download_allowed: (
        bool  # ReleaseSink.download_allowed(source): False until phase 3 is wired, and per policy
    )
    created_at: Iso
    new_units: int  # released units in this profile's unread notifications that it has not opened yet
    check_state: FollowCheckState
    last_check_at: Iso | None
    next_check_at: Iso | None


class FollowList(_Model):
    items: list[FollowItem]


class TrackFollow(_Model):
    track_id: Id
    source_id: str
    language: str
    followable: bool
    following: FollowItem | None
    new_unit_ids: list[Id]  # released units of this track in unread notifications, reading order


class WorkFollows(_Model):
    """E61: the follow state of every track of one work, for the work page."""

    work_id: Id
    tracks: list[TrackFollow]


class FollowRemoved(_Model):
    """E63: the follow is inactive now and can be restored with E64 until ``undo_until``."""

    track_id: Id
    undo_until: Iso


class FollowCheckRequested(_Model):
    """E69: ``queued`` is false when the track was checked less than FOLLOW_MANUAL_CHECK_MIN_S ago."""

    track_id: Id
    queued: bool
    next_check_at: Iso | None


class NotificationUnit(_Model):
    unit_id: Id
    number: str | None
    title: str | None


class Notification(_Model):
    id: Id
    kind: Literal["release"]
    work_id: Id
    work_title: str
    cover_id: str | None
    track_id: Id
    source_id: str
    language: str
    unit_count: int
    units: list[NotificationUnit]  # the first NOTIFY_PREVIEW_UNITS released units, reading order
    created_at: Iso
    read: bool


class NotificationPage(_Model):
    """E65: newest first, keyset-paged; ``next_before`` is an opaque cursor (null on the last page)."""

    items: list[Notification]
    unread: int
    next_before: str | None


class NotificationsRead(_Strict):
    """E66: exactly one of ``ids`` (1..NOTIFICATIONS_PAGE_MAX), ``work_id`` or ``all = true``."""

    ids: list[Id] | None = None
    work_id: Id | None = None
    all: bool = False

    @field_validator("ids")
    @classmethod
    def _dedupe(cls, v: list[Id] | None) -> list[Id] | None:
        if v is None:
            return None
        out = list(dict.fromkeys(v))
        if not out:
            raise ValueError("ids must not be empty")
        if len(out) > defaults.NOTIFICATIONS_PAGE_MAX:
            raise ValueError(f"at most {defaults.NOTIFICATIONS_PAGE_MAX} ids")
        return out

    @model_validator(mode="after")
    def _exactly_one(self) -> NotificationsRead:
        chosen = (self.ids is not None) + (self.work_id is not None) + bool(self.all)
        if chosen != 1:
            raise ValueError("give exactly one of ids, work_id or all")
        return self


class NotificationsReadResult(_Model):
    unread: int


class WorkNewUnits(_Model):
    work_id: Id
    new_units: int


class FollowSummary(_Model):
    """E67: the nav badge (unread notifications) and the "new chapters" badge per work (only works with > 0)."""

    unread: int
    works: list[WorkNewUnits]


class LiveEvent(_Model):
    """The JSON ``data:`` of one E68 server-sent event. Thin: ids and counts only (API-EVENT-009)."""

    type: LiveEventType
    unread: int | None = None
    work_id: Id | None = None
    track_id: Id | None = None
    notification_id: Id | None = None
    check_state: FollowCheckState | None = None
