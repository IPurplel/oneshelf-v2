"""`python -m oneshelf`: run uvicorn with Config.from_env()."""

from __future__ import annotations

import logging

import uvicorn

from oneshelf.app import create_app
from oneshelf.config import Config


def main() -> None:
    config = Config.from_env()
    logging.basicConfig(level=config.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run(create_app(config), host=config.bind, port=config.port, log_level=config.log_level.lower())


if __name__ == "__main__":
    main()
