"""Request dependencies (CONTRACT FILE; docs/plan/phase-1.md 4.2). The one place the PIN-unlock rule is enforced."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request, Response

from oneshelf.api.schemas import SessionState, household_schema, profile_schema
from oneshelf.config import Config
from oneshelf.core.caches import Caches
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import LazyConnection
from oneshelf.files.downloads import DownloadEngine
from oneshelf.files.importer import ImportWorker
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.scheduler import BackupScheduler
from oneshelf.files.storage import StorageRoots
from oneshelf.files.types import ContentStore
from oneshelf.history.types import HistorySink
from oneshelf.organise.corrections import CorrectionStore
from oneshelf.profiles import households_repo
from oneshelf.profiles.models import HouseholdRow, ProfileRow, SessionView
from oneshelf.profiles.pin_guard import PinGuard
from oneshelf.profiles.session_repo import SessionStore, count_profiles
from oneshelf.reader.fetcher import ReaderFetcher
from oneshelf.reader.pdf_types import PdfRenderer
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry

SESSION_COOKIE = "oneshelf_session"


def get_config(request: Request) -> Config:
    config: Config = request.app.state.config
    return config


def get_conn(request: Request) -> Iterator[LazyConnection]:
    """Connects on first use; a request answered from the SessionStore memo + RAM tier opens no connection (P-7)."""
    conn = LazyConnection(get_config(request).db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_registry(request: Request) -> SourceRegistry:
    registry: SourceRegistry = request.app.state.registry
    return registry


def get_caches(request: Request) -> Caches:
    caches: Caches = request.app.state.caches
    return caches


def get_fetcher(request: Request) -> ReaderFetcher:
    fetcher: ReaderFetcher = request.app.state.fetcher
    return fetcher


def get_pdf_renderer(request: Request) -> PdfRenderer:
    renderer: PdfRenderer = request.app.state.pdf_renderer
    return renderer


# ---- phase 3 (files). The engine, store, roots, import worker and scheduler exist only once their package is
# implemented (until then the lifespan leaves them unset): a route that needs one answers 503, never a 500.
def _files_service(request: Request, name: str) -> object:
    service = getattr(request.app.state, name, None)
    if service is None:
        raise ApiError(503, "INTERNAL", "service not available")
    return service


def get_local_index(request: Request) -> LocalIndex:
    index: LocalIndex = request.app.state.local_index
    return index


def get_content_store(request: Request) -> ContentStore:
    store: ContentStore = _files_service(request, "content_store")  # type: ignore[assignment]
    return store


def get_storage_roots(request: Request) -> StorageRoots:
    roots: StorageRoots = _files_service(request, "storage_roots")  # type: ignore[assignment]
    return roots


def get_download_engine(request: Request) -> DownloadEngine:
    engine: DownloadEngine = _files_service(request, "download_engine")  # type: ignore[assignment]
    return engine


def get_import_worker(request: Request) -> ImportWorker:
    worker: ImportWorker = _files_service(request, "import_worker")  # type: ignore[assignment]
    return worker


def get_backup_scheduler(request: Request) -> BackupScheduler:
    scheduler: BackupScheduler = _files_service(request, "backup_scheduler")  # type: ignore[assignment]
    return scheduler


def get_sessions(request: Request) -> SessionStore:
    sessions: SessionStore = request.app.state.sessions
    return sessions


def get_pin_guard(request: Request) -> PinGuard:
    guard: PinGuard = request.app.state.pin_guard
    return guard


def get_sign_in_guard(request: Request) -> PinGuard:
    """Household sign-ins count apart from PINs: a locked sign-in must not lock a manager out, or the reverse."""
    guard: PinGuard = request.app.state.sign_in_guard
    return guard


def client_address(request: Request) -> str:
    """ASGI peer host: the PIN guard's per-client key. X-Forwarded-For is ignored in phase 1."""
    return request.client.host if request.client else "unknown"


def current_session(request: Request, conn: LazyConnection = Depends(get_conn)) -> SessionView | None:
    """Never raises PIN_REQUIRED; used by the open routes E4-E6, which report the lock instead."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return get_sessions(request).resolve(token, lambda: conn)


def current_household(
    session: SessionView | None = Depends(current_session), conn: LazyConnection = Depends(get_conn)
) -> HouseholdRow | None:
    """What this device is signed in to; without a session, the only household while it has no password (4.6)."""
    if session is not None and session.household is not None:
        return session.household
    return households_repo.open_household(conn)


def session_state(
    household: HouseholdRow | None, profile: ProfileRow | None = None, *, locked: str | None = None
) -> SessionState:
    return SessionState(
        household=household_schema(household) if household else None,
        sign_in_required=household is None,
        profile=profile_schema(profile) if profile else None,
        setup_required=False,
        locked_profile_id=locked,
    )


def current_profile(
    request: Request,
    session: SessionView | None = Depends(current_session),
) -> ProfileRow | None:
    """The session's profile. An owner session that is not PIN-unlocked -> 401 PIN_REQUIRED, so a locked owner
    session can use no profile route at all."""
    if session is None or session.profile is None:
        return None
    if not get_sessions(request).is_unlocked(session):
        raise ApiError(401, "PIN_REQUIRED", "the owner PIN is required", profile_id=session.profile.id)
    return session.profile


def require_profile(
    profile: ProfileRow | None = Depends(current_profile),
    session: SessionView | None = Depends(current_session),
    conn: LazyConnection = Depends(get_conn),
) -> ProfileRow:
    if profile is not None:
        return profile
    household = current_household(session, conn)  # only now: a request with a profile needs no query for it
    if count_profiles(conn) == 0:
        raise ApiError(409, "SETUP_REQUIRED", "no profile exists yet")
    if household is None:
        raise ApiError(401, "SIGN_IN_REQUIRED", "sign in to a household first")
    raise ApiError(401, "PROFILE_REQUIRED", "choose a profile first")


def require_household(
    household: HouseholdRow | None = Depends(current_household), conn: LazyConnection = Depends(get_conn)
) -> HouseholdRow:
    if household is not None:
        return household
    if count_profiles(conn) == 0:
        raise ApiError(409, "SETUP_REQUIRED", "no profile exists yet")
    raise ApiError(401, "SIGN_IN_REQUIRED", "sign in to a household first")


def require_manager(
    request: Request,
    session: SessionView | None = Depends(current_session),
    profile: ProfileRow = Depends(require_profile),
) -> ProfileRow:
    """The manager of the device's household AND a PIN-unlocked session. Their powers end at that household: every
    route that takes a profile id looks it up inside ``profile.household_id``."""
    if not profile.is_manager:
        raise ApiError(403, "MANAGER_REQUIRED", "only the household's manager can do this")
    if session is None or not get_sessions(request).is_unlocked(session):
        raise ApiError(401, "PIN_REQUIRED", "the manager PIN is required", profile_id=profile.id)
    return profile


def require_owner(
    request: Request,
    session: SessionView | None = Depends(current_session),
    profile: ProfileRow = Depends(require_profile),
) -> ProfileRow:
    """The server admin (sources, storage, backups, households) AND a PIN-unlocked session, re-checked here (defence in depth)."""
    if not profile.is_owner:
        raise ApiError(403, "OWNER_REQUIRED", "only the owner can do this")
    if session is None or not get_sessions(request).is_unlocked(session):
        raise ApiError(401, "PIN_REQUIRED", "the owner PIN is required", profile_id=profile.id)
    return profile


def set_session_cookie(response: Response, token: str, *, secure: bool) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=defaults.SESSION_COOKIE_MAX_AGE_S,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, samesite="lax")


# ---- phase 5 (docs/plan/phase-5.md 4.5) --------------------------------------------------------------------------
def get_history(request: Request) -> HistorySink:
    """The reading-history sink (in-memory recorder; NullHistorySink until P5-4 lands)."""
    sink: HistorySink = request.app.state.history
    return sink


def get_corrections(request: Request) -> CorrectionStore:
    """The per-profile metadata-correction memo (organise.corrections)."""
    store: CorrectionStore = request.app.state.corrections
    return store
