"""Every request/response model of phase 1 (CONTRACT FILE; docs/plan/phase-1.md 3.1) plus converters.

Same names and fields as frontend/src/api/types.ts; snake_case on the wire. Optional fields are always present
(as null). PIN fields are SecretStr and are normalised to ASCII digits; they are never echoed or logged.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from oneshelf.core.text import normalize_key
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
    # an account per person (ARCHITECTURE 4.6)
    "ACCOUNTS_OFF",
    "SIGN_IN_FAILED",
    "SIGN_IN_LOCKED",
    "SIGN_UP_CLOSED",
    "SIGN_UP_LOCKED",
    "PASSWORD_REQUIRED",
    "PASSWORD_INVALID",
    "PASSWORD_CHANGE_REQUIRED",
    "USERNAME_TAKEN",
    "PROFILE_NAME_TAKEN",
    "PROFILE_LIMIT",
    "CANNOT_DELETE_OWNER",
    # phase 5 (Organise): a stale revision or order (409), a name already used by this profile (409), a cap (409)
    "EDIT_CONFLICT",
    "NAME_TAKEN",
    "LIMIT_REACHED",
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
    "DOWNLOADS_BLOCKED",
    "STORAGE_LIMIT",
    "ACCOUNT_SUSPENDED",
    "MONITOR_LOCKED",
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


def _check_username(value: str) -> str:
    """Letters of any script, digits, dot, dash and underscore; no spaces."""
    name = unicodedata.normalize("NFKC", value.strip())
    if not defaults.USERNAME_MIN <= len(name) <= defaults.USERNAME_MAX:
        raise ValueError(f"a username has {defaults.USERNAME_MIN}-{defaults.USERNAME_MAX} characters")
    if not all(c.isalnum() or c in "._-" for c in name):
        raise ValueError("letters, digits, dot, dash and underscore only")
    return name


Username = Annotated[str, AfterValidator(_check_username)]
Password = Annotated[SecretStr, Field(min_length=defaults.PASSWORD_MIN, max_length=defaults.PASSWORD_MAX)]
"""A new password. Never logged, echoed or returned."""
TypedPassword = Annotated[SecretStr, Field(min_length=1, max_length=defaults.PASSWORD_MAX)]
"""One being checked: its length must not say anything a wrong one would not."""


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
    reason: str | None = None  # IMPORT_INVALID: why the file was refused; SOURCE_UNAVAILABLE: visitor_check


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
    can_add_people: bool = False


class Person(Profile):
    """An account as its own person and whoever added it see it."""

    username: str | None = None
    has_password: bool = False
    self_created: bool = False  # made their own account


class PersonList(_Model):
    items: list[Person]


class SignIn(_Strict):
    username: str = Field(min_length=1, max_length=80)
    password: TypedPassword
    client_label: str | None = Field(default=None, max_length=40)


class SignUp(_Strict):
    """Someone new, by themselves. The look (letters, colour) is chosen for them and can be changed later."""

    name: str = Field(min_length=1, max_length=40)
    username: Username
    password: Password
    ui_language: UiLanguage = "ar"
    client_label: str | None = Field(default=None, max_length=40)


class SignUpSetting(_Strict):
    open: bool


class PasswordCheck(_Strict):
    password: TypedPassword


class OwnAccountUpdate(_Strict):
    username: Username | None = None
    current_password: TypedPassword | None = None
    new_password: Password | None = None


class PersonAccountUpdate(_Strict):
    username: Username | None = None
    password: Password | None = None
    can_add_people: bool | None = None


class ProfileCreate(_Strict):
    name: str = Field(min_length=1, max_length=40)
    avatar: str = Field(min_length=1, max_length=16)
    color: ProfileColor
    ui_language: UiLanguage | None = None


class PersonCreate(ProfileCreate):
    """While accounts are on, a new person needs a username and a first password; while they are off, neither."""

    username: Username | None = None
    password: Password | None = None
    can_add_people: bool = False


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
    accounts_on: bool = False  # sign in with a username; the picker lists only this browser's accounts
    sign_up_open: bool = False  # anyone who reaches the app may make an account
    password_change_required: bool = False  # someone else chose the password of a person who adds people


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
    # two facing pages on a wide landscape screen; auto = on there, off elsewhere (DESIGN 11)
    spread: Literal["auto", "single", "double"]


class ReaderBookSettings(_Strict):
    theme: Literal["light", "sepia", "dark"]
    font: Literal["serif", "sans"]
    font_scale: float = Field(ge=0.8, le=2.0)
    line_height: float = Field(ge=1.2, le=2.2)
    measure: Literal["normal", "wide"]  # the text column on a desktop


class AutoDownloadSettings(_Strict):
    """O-20 / INV-8: download the next N units while reading; 0 = off (the default)."""

    next_units: int = Field(ge=0, le=defaults.AUTO_DOWNLOAD_MAX_NEXT, strict=True)


class ProfileSettingsPatch(_Strict):
    """PATCH /me/settings body: every key optional; nested objects are merged key by key (documented shape; the
    route validates the merged result)."""

    content_languages: list[str] | None = Field(
        default=None, min_length=1, max_length=defaults.PROFILE_CONTENT_LANGUAGES_MAX
    )
    reader_pages: dict[str, Any] | None = None
    reader_book: dict[str, Any] | None = None
    auto_download: AutoDownloadSettings | None = None
    # Discover (phase 6, owner request 2026-12-20): which sources this profile's Discover draws from, in order.
    # null = every source with the `latest` capability the profile can see; [] = none.
    discover_sources: list[str] | None = Field(default=None, max_length=defaults.SOURCE_LIST_MAX)


class ProfileSettings(_Model):
    content_languages: list[str] = Field(min_length=1, max_length=defaults.PROFILE_CONTENT_LANGUAGES_MAX)
    reader_pages: ReaderPagesSettings
    reader_book: ReaderBookSettings
    auto_download: AutoDownloadSettings
    discover_sources: list[str] | None = None  # see ProfileSettingsPatch.discover_sources
    content_filter: ContentFilter  # READ-ONLY here (set by the owner via E42)


# ---- sources / catalogue --------------------------------------------------------------------
class SourceInfo(_Model):
    id: str
    name: str
    kinds: list[ContentType]
    languages: list[str] | None
    capabilities: list[Capability]
    homepage_url: str
    search_url: str | None = None  # the site's own search page, ready for an encoded query at its end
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
        return _clean_names(v, max_items=defaults.SOURCE_LIST_MAX, max_chars=40, what="source id")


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
    # True for a moment after a work is opened from a search result: the source's own page (full description, larger
    # cover) is still being read; ask again
    details_pending: bool = False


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
    # how far down the page the screen starts; only sent for pages taller than the screen (long strips)
    offset: float | None = Field(default=None, ge=0, le=1)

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
    next_unit: ContinueUnit | None = None  # the same unit, with its number and title for the label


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
    # phase 5: EpubTextAnchor offsets are computed for this version
    sanitizer_version: int = defaults.SANITIZER_VERSION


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
        can_add_people=row.can_add_people,
    )


def person_schema(row: ProfileRow) -> Person:
    return Person(
        **profile_schema(row).model_dump(),
        username=row.username,
        has_password=row.has_password,
        self_created=row.self_created,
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
    cover_id: str | None = None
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


# ==== phase 5: Organise (CONTRACT, docs/plan/phase-5.md 4.3; mirrored in frontend/src/api/types.ts) ===============
# Everything here is per profile. Creates carry a client operation id (`op_id`): replaying a create with the same
# op_id answers 200 with the row it made the first time (201 the first time) and never makes a second row (API-REL-001).
OpId = Annotated[
    str,
    Field(
        min_length=defaults.OP_ID_MIN_CHARS, max_length=defaults.OP_ID_MAX_CHARS, pattern=r"^[A-Za-z0-9_-]+$"
    ),
]
CorrectableType = Literal["manga", "manhwa", "manhua", "comic", "book", "novel", "paper", "other"]
StatsRange = Literal["7d", "30d", "365d", "all"]
SmartState = Literal["unread", "reading", "completed"]
SmartSort = Literal["recent", "title", "added", "progress"]


def _clean_text(v: str, *, max_chars: int, what: str) -> str:
    """NFC, trimmed, non-empty, at most ``max_chars``."""
    out = unicodedata.normalize("NFC", v).strip()
    if not out:
        raise ValueError(f"{what} must not be empty")
    if len(out) > max_chars:
        raise ValueError(f"{what} must be at most {max_chars} characters")
    return out


def _clean_name(v: str, *, max_chars: int, what: str) -> str:
    """``_clean_text`` for a name that is looked up by its key: it must not fold away to nothing (only tatweel)."""
    out = _clean_text(v, max_chars=max_chars, what=what)
    if not normalize_key(out):
        raise ValueError(f"{what} must not be empty")
    return out


def _optional_text(v: str | None, *, max_chars: int, what: str) -> str | None:
    """None or blank -> None; otherwise as ``_clean_text``."""
    if v is None or not v.strip():
        return None
    return _clean_text(v, max_chars=max_chars, what=what)


def _unique_ids(v: list[str], *, max_items: int) -> list[str]:
    if len(set(v)) != len(v):
        raise ValueError("ids must not repeat")
    if len(v) > max_items:
        raise ValueError(f"at most {max_items} ids")
    return v


# ---- collections (E80-E84) ----------------------------------------------------------------------------------------
class CollectionCreate(_Strict):
    op_id: OpId
    name: str
    description: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean_name(v, max_chars=defaults.COLLECTION_NAME_MAX_CHARS, what="name")

    @field_validator("description")
    @classmethod
    def _description(cls, v: str | None) -> str | None:
        return _optional_text(v, max_chars=defaults.COLLECTION_DESCRIPTION_MAX_CHARS, what="description")


class CollectionPatch(_Strict):
    """Absent = unchanged; ``description: null`` (or blank) clears it (API-DATA-003: use ``model_fields_set``)."""

    name: str | None = None
    description: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return (
            None if v is None else _clean_name(v, max_chars=defaults.COLLECTION_NAME_MAX_CHARS, what="name")
        )

    @field_validator("description")
    @classmethod
    def _description(cls, v: str | None) -> str | None:
        return _optional_text(v, max_chars=defaults.COLLECTION_DESCRIPTION_MAX_CHARS, what="description")


class CollectionSummary(_Model):
    id: Id
    name: str
    description: str | None = None
    item_count: int  # visible to this profile (content filter / hidden sources applied)
    cover_ids: list[str]  # up to COLLECTION_COVER_IDS, in collection order
    has_work: bool | None = None  # only with ?work_id= on E80: is that work in this collection
    created_at: Iso
    updated_at: Iso


class CollectionList(_Model):
    items: list[CollectionSummary]  # in the profile's order


class CollectionItem(_Model):
    work: WorkSummary  # corrections applied
    added_at: Iso
    on_shelf: bool
    progress: ShelfProgress


class CollectionDetail(CollectionSummary):
    items: list[CollectionItem]  # in collection order
    hidden_count: int = 0  # members hidden from this profile by its content filter / hidden sources


class CollectionOrder(_Strict):
    collection_ids: list[Id]

    @field_validator("collection_ids")
    @classmethod
    def _ids(cls, v: list[str]) -> list[str]:
        return _unique_ids(v, max_items=defaults.COLLECTIONS_MAX)


class CollectionItemsOrder(_Strict):
    """The visible members in their new order (exactly the set the profile sees; hidden ones keep their slots)."""

    work_ids: list[Id]

    @field_validator("work_ids")
    @classmethod
    def _ids(cls, v: list[str]) -> list[str]:
        return _unique_ids(v, max_items=defaults.COLLECTION_ITEMS_MAX)


# ---- tags (E85-E87) -------------------------------------------------------------------------------------------------
class Tag(_Model):
    id: Id
    name: str
    work_count: int  # visible works carrying the tag


class TagList(_Model):
    items: list[Tag]  # by name key


class TagCreate(_Strict):
    op_id: OpId
    name: str

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean_name(v, max_chars=defaults.TAG_NAME_MAX_CHARS, what="tag")


class TagPatch(_Strict):
    name: str

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean_name(v, max_chars=defaults.TAG_NAME_MAX_CHARS, what="tag")


class WorkTags(_Model):
    work_id: Id
    tags: list[Tag]


class WorkTagsWrite(_Strict):
    """The complete set of the work's tags, by name; unknown names create tags (same name key = same tag)."""

    names: list[str]

    @field_validator("names")
    @classmethod
    def _names(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for raw in v:
            name = _clean_name(raw, max_chars=defaults.TAG_NAME_MAX_CHARS, what="tag")
            key = normalize_key(name)
            if key not in seen:
                seen.add(key)
                out.append(name)
        if len(out) > defaults.TAGS_PER_WORK_MAX:
            raise ValueError(f"at most {defaults.TAGS_PER_WORK_MAX} tags per work")
        return out


# ---- notes (E88) ----------------------------------------------------------------------------------------------------
class Note(_Model):
    work_id: Id
    text: str  # "" when there is no note
    revision: int  # 0 when there is no note
    updated_at: Iso | None = None


class NoteWrite(_Strict):
    """Revision CAS like progress: base_revision 0 creates; a stale base -> 409 EDIT_CONFLICT. Blank text deletes."""

    text: str = Field(max_length=defaults.NOTE_MAX_CHARS)
    base_revision: int = Field(ge=0)


# ---- bookmarks and highlights (E89-E92) -------------------------------------------------------------------------------
class Bookmark(_Model):
    id: Id
    unit_id: Id
    work_id: Id
    locator: Locator
    label: str | None = None
    created_at: Iso
    updated_at: Iso


class BookmarkCreate(_Strict):
    op_id: OpId
    locator: Locator
    label: str | None = None

    @field_validator("label")
    @classmethod
    def _label(cls, v: str | None) -> str | None:
        return _optional_text(v, max_chars=defaults.BOOKMARK_LABEL_MAX_CHARS, what="label")


class BookmarkPatch(_Strict):
    label: str | None = None

    @field_validator("label")
    @classmethod
    def _label(cls, v: str | None) -> str | None:
        return _optional_text(v, max_chars=defaults.BOOKMARK_LABEL_MAX_CHARS, what="label")


class EpubTextAnchor(_Strict):
    """A text range in one sanitized spine item (W3C TextPosition + TextQuote selectors): ``start``/``end`` are
    offsets into the item's text content as served for ``sanitizer_version``; ``exact``/``prefix``/``suffix``
    re-anchor the range when the offsets no longer match."""

    type: Literal["epub_text"]
    spine_index: int = Field(ge=0)
    spine_count: int = Field(ge=1)
    start: int = Field(ge=0)
    end: int = Field(ge=1)
    exact: str = Field(min_length=1, max_length=defaults.HIGHLIGHT_QUOTE_MAX_CHARS)
    prefix: str = Field(default="", max_length=defaults.HIGHLIGHT_CONTEXT_MAX_CHARS)
    suffix: str = Field(default="", max_length=defaults.HIGHLIGHT_CONTEXT_MAX_CHARS)
    sanitizer_version: int = Field(ge=1)

    @model_validator(mode="after")
    def _bounds(self) -> EpubTextAnchor:
        if self.spine_index >= self.spine_count:
            raise ValueError("spine_index must be below spine_count")
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class PageRegionAnchor(_Strict):
    """A rectangle on one page image (manga or PDF page), in fractions of the page's width and height."""

    type: Literal["page_region"]
    page_index: int = Field(ge=0)
    page_count: int = Field(ge=1)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _bounds(self) -> PageRegionAnchor:
        if self.page_index >= self.page_count:
            raise ValueError("page_index must be below page_count")
        if self.x + self.w > 1 + 1e-9 or self.y + self.h > 1 + 1e-9:
            raise ValueError("the region must stay on the page")
        return self


HighlightAnchor = Annotated[EpubTextAnchor | PageRegionAnchor, Field(discriminator="type")]


class Highlight(_Model):
    id: Id
    unit_id: Id
    work_id: Id
    anchor: HighlightAnchor
    note: str | None = None
    created_at: Iso
    updated_at: Iso


class HighlightCreate(_Strict):
    op_id: OpId
    anchor: HighlightAnchor
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return _optional_text(v, max_chars=defaults.HIGHLIGHT_NOTE_MAX_CHARS, what="note")


class HighlightPatch(_Strict):
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return _optional_text(v, max_chars=defaults.HIGHLIGHT_NOTE_MAX_CHARS, what="note")


class UnitAnnotations(_Model):
    unit_id: Id
    bookmarks: list[Bookmark]  # by position in the unit
    highlights: list[Highlight]


class WorkAnnotationGroup(_Model):
    unit: ContinueUnit
    bookmarks: list[Bookmark]
    highlights: list[Highlight]


class WorkAnnotations(_Model):
    work_id: Id
    groups: list[WorkAnnotationGroup]  # units in track order; only units that hold an annotation


# ---- reading history and stats (E93-E95) -------------------------------------------------------------------------------
class HistoryEntry(_Model):
    id: Id
    work: WorkSummary  # corrections applied
    unit: ContinueUnit
    started_at: Iso
    ended_at: Iso
    active_seconds: int
    completed: bool  # the unit reached "read" during this session


class HistoryPage(_Model):
    items: list[HistoryEntry]  # newest first
    next_before: str | None = None  # opaque keyset cursor (API-PAGE-003); None on the last page


class HistorySettings(_Strict):
    enabled: bool


class StatsWork(_Model):
    work: WorkSummary
    active_seconds: int


class ReadingStats(_Model):
    range: StatsRange
    tz: str  # IANA zone the days were counted in
    active_seconds: int
    sessions: int
    days_read: int
    units_completed: int
    works_read: int
    current_streak_days: int
    longest_streak_days: int
    top_works: list[StatsWork]  # up to STATS_TOP_WORKS, most time first


# ---- metadata corrections (E96) ------------------------------------------------------------------------------------------
class WorkCorrection(_Model):
    work_id: Id
    title: str | None = None  # None = the source's value is used
    content_type: CorrectableType | None = None
    reading_direction: Direction | None = None
    source_title: str
    source_content_type: ContentType
    updated_at: Iso | None = None  # None when there is no correction


class WorkCorrectionWrite(_Strict):
    """The full correction (PUT): every field the profile wants to override; null fields use the source."""

    title: str | None = None
    content_type: CorrectableType | None = None
    reading_direction: Direction | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return _optional_text(v, max_chars=defaults.CORRECTION_TITLE_MAX_CHARS, what="title")

    @model_validator(mode="after")
    def _something(self) -> WorkCorrectionWrite:
        if self.title is None and self.content_type is None and self.reading_direction is None:
            raise ValueError("correct at least one field (DELETE removes the correction)")
        return self


# ---- smart shelves (E97-E99) ------------------------------------------------------------------------------------------------
class SmartQuery(_Strict):
    """A saved filter over the profile's library (shelf, collections, tags, progress, notes, annotations).
    Empty lists and null booleans mean "any". Ids of deleted tags/collections are ignored when evaluated."""

    v: Literal[1] = 1
    on_shelf: bool | None = None
    states: list[SmartState] = Field(default_factory=list)
    favorite: bool | None = None
    tags_all: list[Id] = Field(default_factory=list)
    tags_any: list[Id] = Field(default_factory=list)
    tags_none: list[Id] = Field(default_factory=list)
    collections_any: list[Id] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    content_types: list[ContentType] = Field(default_factory=list)
    has_note: bool | None = None
    has_annotations: bool | None = None
    text: str = Field(default="", max_length=defaults.SMART_QUERY_TEXT_MAX_CHARS)
    sort: SmartSort = "recent"

    @field_validator("tags_all", "tags_any", "tags_none", "collections_any")
    @classmethod
    def _ids(cls, v: list[str]) -> list[str]:
        return _unique_ids(v, max_items=defaults.SMART_QUERY_MAX_IDS)

    @field_validator("sources")
    @classmethod
    def _sources(cls, v: list[str]) -> list[str]:
        return _unique_ids(v, max_items=defaults.SOURCE_LIST_MAX)

    @field_validator("states")
    @classmethod
    def _states(cls, v: list[SmartState]) -> list[SmartState]:
        return _unique_ids(v, max_items=defaults.SMART_QUERY_MAX_STATES)  # type: ignore[arg-type,return-value]

    @field_validator("content_types")
    @classmethod
    def _content_types(cls, v: list[ContentType]) -> list[ContentType]:
        return _unique_ids(v, max_items=defaults.SMART_QUERY_MAX_CONTENT_TYPES)  # type: ignore[arg-type,return-value]


class SmartShelf(_Model):
    id: Id
    name: str
    query: SmartQuery
    created_at: Iso
    updated_at: Iso


class SmartShelfList(_Model):
    items: list[SmartShelf]  # in the profile's order


class SmartShelfCreate(_Strict):
    op_id: OpId
    name: str
    query: SmartQuery

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _clean_name(v, max_chars=defaults.SMART_SHELF_NAME_MAX_CHARS, what="name")


class SmartShelfPatch(_Strict):
    name: str | None = None
    query: SmartQuery | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return (
            None if v is None else _clean_name(v, max_chars=defaults.SMART_SHELF_NAME_MAX_CHARS, what="name")
        )


class SmartShelfOrder(_Strict):
    smart_shelf_ids: list[Id]

    @field_validator("smart_shelf_ids")
    @classmethod
    def _ids(cls, v: list[str]) -> list[str]:
        return _unique_ids(v, max_items=defaults.SMART_SHELVES_MAX)


class SmartShelfItem(_Model):
    work: WorkSummary  # corrections applied
    entry: ShelfEntry | None = None  # None when the work is not on the shelf
    progress: ShelfProgress


class SmartShelfItems(_Model):
    smart_shelf_id: Id | None = None  # None for a preview of an unsaved query
    items: list[SmartShelfItem]
    truncated: bool = False  # more than SMART_SHELF_ITEMS_MAX matched
    total: int = 0  # how many the shelf holds (capped like the items), also when ``limit`` asked for fewer


# ---- the owner's monitoring page (E120-E127; ARCHITECTURE 4.7) -----------------------------------------
LimitValue = Annotated[int, Field(ge=0, le=defaults.ACCOUNT_LIMIT_MAX)]


class MonitorUnlock(_Strict):
    pin: Pin


class MonitorDefaults(_Strict):
    storage_gib: LimitValue
    others_total_gib: LimitValue


class MonitorLimits(_Strict):
    storage_gib: LimitValue | None = None  # None = the default
    downloads_blocked: bool
    suspended: bool


class MonitorAccount(_Model):
    """An account with the people it added counted in. Never what anyone reads, never who those people are."""

    id: Id
    name: str
    avatar: str
    color: ProfileColor
    username: str | None = None
    is_owner: bool
    created_at: Iso
    added_people: int
    devices: int
    last_active_at: Iso | None = None
    files: int
    used_bytes: int
    downloads_24h: int  # saved in the last 24 hours, and still waiting
    active_downloads: int
    storage_gib: int | None = None
    downloads_blocked: bool
    suspended: bool


class MonitorDeleted(_Model):
    files: int
    bytes: int


class Monitor(_Model):
    now: Iso
    disk_free_bytes: int | None = None
    disk_total_bytes: int | None = None
    saved_bytes: int
    others_bytes: int
    downloads_paused: bool
    defaults: MonitorDefaults
    accounts: list[MonitorAccount]
    deleted_accounts: MonitorDeleted


class MonitorCancelled(_Model):
    cancelled: int


class MonitorFilesDeleted(_Model):
    deleted: int
    remaining: int
