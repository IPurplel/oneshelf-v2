"""`python -m oneshelf`: run uvicorn with Config.from_env()."""

from __future__ import annotations

import contextlib
import logging
import socket
import sys

import uvicorn
from fastapi import FastAPI
from uvicorn.main import STARTUP_FAILURE

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.settings import defaults


class Server(uvicorn.Server):
    """Ends the live-event streams first: uvicorn waits for open requests before the app's own shutdown runs, and
    a tab's stream never ends by itself."""

    def __init__(self, config: uvicorn.Config, app: FastAPI) -> None:
        super().__init__(config)
        self._app = app

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        events = getattr(self._app.state, "events", None)
        if events is not None:
            events.close()
        await super().shutdown(sockets)


def make_server(app: FastAPI, config: Config, *, port: int | None = None) -> Server:
    return Server(
        uvicorn.Config(
            app,
            host=config.bind,
            port=config.port if port is None else port,
            log_level=config.log_level.lower(),
            timeout_graceful_shutdown=defaults.SHUTDOWN_GRACE_S,
        ),
        app,
    )


def main() -> None:
    config = Config.from_env()
    logging.basicConfig(level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    server = make_server(create_app(config), config)
    with contextlib.suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        sys.exit(STARTUP_FAILURE)


if __name__ == "__main__":
    main()
