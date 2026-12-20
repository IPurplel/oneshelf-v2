"""Phase-4 wiring (P4-0; owned by P4-4 afterwards). ``app.py`` calls ``start`` in the lifespan and ``stop`` at
shutdown, so app.py itself changes by two lines (the phase-3 rebase touches the same lifespan).

State on ``app.state``: ``events`` (EventPublisher: the EventBus once P4-6 exists, else NullPublisher),
``release_sink`` (NullReleaseSink until the phase-3 wiring, docs/plan/phase-4.md §6), ``follow_scheduler``
(FollowScheduler once P4-4 exists, else None). Routers read them through the getters below.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request

from oneshelf.config import Config
from oneshelf.events.types import EventPublisher, NullPublisher
from oneshelf.follows.scheduler import FollowScheduler
from oneshelf.follows.types import NullReleaseSink, ReleaseSink
from oneshelf.sources.base import SourceRegistry

log = logging.getLogger("oneshelf.follows.runtime")


def _make_publisher() -> Any:
    try:
        from oneshelf.events.bus import EventBus

        return EventBus()
    except NotImplementedError:  # P4-6 not merged yet
        log.debug("event bus not implemented yet; live events are off")
        return NullPublisher()


def _is_refreshing(app: FastAPI) -> Any:
    def check(track_id: str) -> bool:
        svc = getattr(app.state, "catalog_service", None)
        return bool(svc is not None and svc.is_refreshing(track_id))

    return check


def start(app: FastAPI, config: Config, registry: SourceRegistry) -> None:
    publisher = _make_publisher()
    sink: ReleaseSink = NullReleaseSink()
    app.state.events = publisher
    app.state.release_sink = sink
    scheduler: FollowScheduler | None
    try:
        scheduler = FollowScheduler(
            config.db_path, registry, publisher=publisher, sink=sink, is_refreshing=_is_refreshing(app)
        )
        scheduler.start()
    except NotImplementedError:  # P4-4 not merged yet
        log.debug("follow scheduler not implemented yet")
        scheduler = None
    app.state.follow_scheduler = scheduler


def stop(app: FastAPI) -> None:
    scheduler = getattr(app.state, "follow_scheduler", None)
    if scheduler is not None:
        scheduler.stop()
    publisher = getattr(app.state, "events", None)
    close = getattr(publisher, "close", None)
    if callable(close):
        close()  # ends every open SSE stream so shutdown is not held up


def get_publisher(request: Request) -> EventPublisher:
    publisher: EventPublisher = request.app.state.events
    return publisher


def get_release_sink(request: Request) -> ReleaseSink:
    sink: ReleaseSink = request.app.state.release_sink
    return sink


def get_follow_scheduler(request: Request) -> FollowScheduler | None:
    scheduler: FollowScheduler | None = getattr(request.app.state, "follow_scheduler", None)
    return scheduler
